#include "ads8588.h"
#include "Serial.h"

/*
------------------------------------------------
保存一次采样的8个通道
------------------------------------------------
*/

ADS_Frame ADS_Buffer[SAMPLE_FRAME_NUM];

static ADS_Frame ADS_Data;

volatile uint16_t ADS_WriteIndex = 0;
volatile uint8_t ADC_Running = 0;
volatile uint8_t ADC_Done = 0;

volatile uint32_t ADC_OverrunCount = 0;
volatile uint8_t ADC_ReadDone = 1;

/*
------------------------------------------------
GPIO 初始化
------------------------------------------------
*/

static void GPIO_Config(void)
{
    GPIO_InitTypeDef gpio;

    RCC_APB2PeriphClockCmd(
        RCC_APB2Periph_GPIOA |
        RCC_APB2Periph_GPIOB |
        RCC_APB2Periph_AFIO,
        ENABLE);

    /* PA0~PA7 ADC低8bit */
    gpio.GPIO_Pin = 0x00FF;
    gpio.GPIO_Mode = GPIO_Mode_IN_FLOATING;
    GPIO_Init(GPIOA, &gpio);

    /* PB8~PB15 ADC高8bit */
    gpio.GPIO_Pin = 0xFF00;
    gpio.GPIO_Mode = GPIO_Mode_IN_FLOATING;
    GPIO_Init(GPIOB, &gpio);

    /* 控制引脚 */
    gpio.GPIO_Pin = CONVST_PIN | RD_PIN | CS_PIN;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOB, &gpio);
    CONVST_LOW();
    CS_HIGH();
    RD_HIGH();

    /* BUSY 输入 */
    gpio.GPIO_Pin = BUSY_PIN;
    gpio.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOB, &gpio);
}

/*
------------------------------------------------
EXTI 中断配置
BUSY下降沿
------------------------------------------------
*/

static void EXTI_Config(void)
{
    EXTI_InitTypeDef exti;
    NVIC_InitTypeDef nvic;

    GPIO_EXTILineConfig(GPIO_PortSourceGPIOB, GPIO_PinSource1);

    exti.EXTI_Line    = EXTI_Line1;
    exti.EXTI_Mode    = EXTI_Mode_Interrupt;
    exti.EXTI_Trigger = EXTI_Trigger_Falling;
    exti.EXTI_LineCmd = DISABLE;  // 初始关闭，采样开始时才激活
    EXTI_Init(&exti);

    nvic.NVIC_IRQChannel = EXTI1_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 0;
    nvic.NVIC_IRQChannelSubPriority = 0;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);
}

/*
------------------------------------------------
定时器配置
TIM2：发第一个CONVST + 计时
------------------------------------------------
*/

static void TIM_Config(void)
{
    TIM_TimeBaseInitTypeDef tim;
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2, ENABLE);

    tim.TIM_Prescaler     = 72 - 1;   // 1μs 精度
    tim.TIM_Period        = 65535;
    tim.TIM_ClockDivision = TIM_CKD_DIV1;
    tim.TIM_CounterMode   = TIM_CounterMode_Up;
    TIM_TimeBaseInit(TIM2, &tim);
    TIM_Cmd(TIM2, DISABLE);
    TIM_ClearFlag(TIM2, TIM_FLAG_Update);
    TIM_ITConfig(TIM2, TIM_IT_Update, DISABLE);  // 初始关闭，启动采样时才开

    NVIC_InitTypeDef nvic;
    nvic.NVIC_IRQChannel = TIM2_IRQn;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    nvic.NVIC_IRQChannelPreemptionPriority = 1;
    nvic.NVIC_IRQChannelSubPriority = 0;
    NVIC_Init(&nvic);
}

/*
------------------------------------------------
读取并行数据总线
------------------------------------------------
*/

static uint16_t ADS_ReadBus(void)
{
    uint16_t low;
    uint16_t high;

    low  = GPIOA->IDR & 0x00FF;
    high = GPIOB->IDR & 0xFF00;

    return high | low;
}

/*
------------------------------------------------
读取8通道一帧
------------------------------------------------
*/

void ADS8588_ReadFrame(void)
{
    uint8_t i;

    CS_LOW();

    for(i = 0; i < 8; i++)
    {
        RD_LOW();
        __NOP(); __NOP(); __NOP(); __NOP();
        ADS_Data.ch[i] = ADS_ReadBus();
        RD_HIGH();
        __NOP(); __NOP();
    }

    CS_HIGH();
}

/*
------------------------------------------------
初始化
------------------------------------------------
*/

void ADS8588_Init(void)
{
    GPIO_Config();
    EXTI_Config();
    TIM_Config();
    Serial_Printf("[ADC] Init OK\r\n");
}

/*
------------------------------------------------
TIM2 中断：发出第一个 CONVST，关闭中断，计数器继续跑用于计时
------------------------------------------------
*/

void TIM2_IRQHandler(void)
{
    if(TIM_GetITStatus(TIM2, TIM_IT_Update) != RESET)
    {
        TIM_ClearITPendingBit(TIM2, TIM_IT_Update);
        if(ADC_Running)
        {
            ADC_ReadDone = 0;
            CONVST_HIGH();
            __NOP(); __NOP(); __NOP(); __NOP();
            CONVST_LOW();
            /* 关闭中断，计数器继续运行用于计时 */
            TIM_ITConfig(TIM2, TIM_IT_Update, DISABLE);
        }
    }
}

/*
------------------------------------------------
BUSY 下降沿中断：读数据，链式触发下一次转换
------------------------------------------------
*/

void EXTI1_IRQHandler(void)
{
    if(EXTI_GetITStatus(EXTI_Line1) != RESET)
    {
        EXTI_ClearITPendingBit(EXTI_Line1);
        if(ADC_Running)
        {
            ADS8588_ReadFrame();
            ADS_Buffer[ADS_WriteIndex] = ADS_Data;
            ADS_WriteIndex++;

            if(ADS_WriteIndex >= SAMPLE_FRAME_NUM)
            {
                /* 读取计时结果 */
                uint32_t elapsed_us = TIM2->CNT;
                TIM_Cmd(TIM2, DISABLE);
                TIM_ClearFlag(TIM2, TIM_FLAG_Update);
                /* 恢复 TIM2 中断，供下次采样使用 */
                TIM_ITConfig(TIM2, TIM_IT_Update, ENABLE);

                ADC_Running  = 0;
                ADC_ReadDone = 0;

                /* 关闭 BUSY 中断 */
                EXTI_InitTypeDef exti;
                exti.EXTI_Line    = EXTI_Line1;
                exti.EXTI_Mode    = EXTI_Mode_Interrupt;
                exti.EXTI_Trigger = EXTI_Trigger_Falling;
                exti.EXTI_LineCmd = DISABLE;
                EXTI_Init(&exti);

                uint32_t actual_rate = (uint32_t)SAMPLE_FRAME_NUM * 1000000 / elapsed_us;
                Serial_Printf("[ADC] Sampling done, overrun=%lu, time=%luus, rate=%luHz\r\n",
                    ADC_OverrunCount, elapsed_us, actual_rate);
                ADC_Done = 1;
            }
            else
            {
                /* 链式触发下一次转换 */
                CONVST_HIGH();
                __NOP(); __NOP(); __NOP(); __NOP();
                CONVST_LOW();
                ADC_ReadDone = 1;
            }
        }
    }
}

/*
------------------------------------------------
启动采样
------------------------------------------------
*/

void ADS8588_StartSampling(void)
{
    ADS_WriteIndex   = 0;
    ADC_Running      = 1;
    ADC_OverrunCount = 0;
    ADC_ReadDone     = 1;

    /* TIM2 是32位计数器，直接写寄存器扩展ARR到最大 */
    TIM2->ARR = 0xFFFF;

    /* 打开 BUSY 中断 */
    EXTI_InitTypeDef exti;
    exti.EXTI_Line    = EXTI_Line1;
    exti.EXTI_Mode    = EXTI_Mode_Interrupt;
    exti.EXTI_Trigger = EXTI_Trigger_Falling;
    exti.EXTI_LineCmd = ENABLE;
    EXTI_Init(&exti);

    /* 清除残留标志，开启中断，启动 TIM2 */
    TIM_ClearFlag(TIM2, TIM_FLAG_Update);
    TIM_ITConfig(TIM2, TIM_IT_Update, ENABLE);
    TIM_SetCounter(TIM2, 0);
    TIM_Cmd(TIM2, ENABLE);

    Serial_Printf("[ADC] Sampling start\r\n");
}

/*
------------------------------------------------
发送采样缓冲区
------------------------------------------------
*/

void ADS8588_SendBuffer(void)
{
    uint16_t i;
    uint8_t *p;

    /* 帧头 */
    Serial_SendByte(0xAA);
    Serial_SendByte(0x55);

    for(i = 0; i < SAMPLE_FRAME_NUM; i++)
    {
        p = (uint8_t*)&ADS_Buffer[i];
        Serial_SendArray(p, 16);  // 8通道 × 2字节
    }

    /* 帧尾 */
    Serial_SendByte(0x55);
    Serial_SendByte(0xAA);
}

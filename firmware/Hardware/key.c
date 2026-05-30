#include "key.h"
#include "system_ctrl.h"
#include "Serial.h"

#define KEY_PIN         GPIO_Pin_11
#define DEBOUNCE_MS     20          // 消抖时长，可根据按键质量调整


/* -------- TIM4 单次定时器（消抖用） -------- */
static void TIM4_Debounce_Init(void)
{
    TIM_TimeBaseInitTypeDef tim;
    NVIC_InitTypeDef nvic;

    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM4, ENABLE);

    /* 72MHz / 7200 = 10kHz，Period = 200 → 20ms */
    tim.TIM_Prescaler     = 7200 - 1;
    tim.TIM_Period        = DEBOUNCE_MS * 10 - 1;   // 20ms
    tim.TIM_CounterMode   = TIM_CounterMode_Up;
    tim.TIM_ClockDivision = TIM_CKD_DIV1;
    TIM_TimeBaseInit(TIM4, &tim);

    /* 单次模式：溢出一次后自动停止 */
    TIM_SelectOnePulseMode(TIM4, TIM_OPMode_Single);

    TIM_ClearFlag(TIM4, TIM_FLAG_Update);
    TIM_ITConfig(TIM4, TIM_IT_Update, ENABLE);

    nvic.NVIC_IRQChannel                   = TIM4_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 2;     // 与按键 EXTI 同级
    nvic.NVIC_IRQChannelSubPriority        = 1;
    nvic.NVIC_IRQChannelCmd                = ENABLE;
    NVIC_Init(&nvic);

    /* 初始不启动 */
    TIM_Cmd(TIM4, DISABLE);
}

/* -------- 对外接口 -------- */
void KEY_Init(void)
{
    GPIO_InitTypeDef gpio;
    EXTI_InitTypeDef exti;
    NVIC_InitTypeDef nvic;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_AFIO, ENABLE);

    gpio.GPIO_Pin  = KEY_PIN;
    gpio.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOA, &gpio);

    GPIO_EXTILineConfig(GPIO_PortSourceGPIOA, GPIO_PinSource11);

    exti.EXTI_Line    = EXTI_Line11;
    exti.EXTI_Mode    = EXTI_Mode_Interrupt;
    exti.EXTI_Trigger = EXTI_Trigger_Falling;
    exti.EXTI_LineCmd = ENABLE;
    EXTI_Init(&exti);

    nvic.NVIC_IRQChannel                   = EXTI15_10_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 2;
    nvic.NVIC_IRQChannelSubPriority        = 0;
    nvic.NVIC_IRQChannelCmd                = ENABLE;
    NVIC_Init(&nvic);

    TIM4_Debounce_Init();
}

/* -------- EXTI 中断：检测到下降沿，启动消抖定时器 -------- */
void EXTI15_10_IRQHandler(void)
{
    if (EXTI_GetITStatus(EXTI_Line11) != RESET)
    {
        EXTI_ClearITPendingBit(EXTI_Line11);

        /* 关闭 EXTI，防止抖动期间重复触发 */
        EXTI_InitTypeDef exti;
        exti.EXTI_Line    = EXTI_Line11;
        exti.EXTI_Mode    = EXTI_Mode_Interrupt;
        exti.EXTI_Trigger = EXTI_Trigger_Falling;
        exti.EXTI_LineCmd = DISABLE;
        EXTI_Init(&exti);

        /* 启动消抖定时器（单次 20ms） */
        TIM_SetCounter(TIM4, 0);
        TIM_Cmd(TIM4, ENABLE);
    }
}

/* -------- TIM4 中断：消抖时间到，确认电平 -------- */
void TIM4_IRQHandler(void)
{
    if (TIM_GetITStatus(TIM4, TIM_IT_Update) != RESET)
    {
        TIM_ClearITPendingBit(TIM4, TIM_IT_Update);

        /* 读引脚，低电平才是真实按下（上拉输入） */
        if (GPIO_ReadInputDataBit(GPIOA, KEY_PIN) == Bit_RESET)
        {
            Serial_Printf("Key Pressed!\r\n"); // <--- 加入串口打印确认物理按键有效
            if (System_Busy == 0)
            {
                System_Busy = 1;
                System_StartTx();
            }
            else
            {
                // 如果看到这句话，说明系统卡在等待 ADC 了！
                Serial_Printf("System is Busy! Ignored.\r\n");
            }
        }

        /* 不管是否触发业务，都重新开启 EXTI，等待下一次按键 */
        EXTI_InitTypeDef exti;
        exti.EXTI_Line    = EXTI_Line11;
        exti.EXTI_Mode    = EXTI_Mode_Interrupt;
        exti.EXTI_Trigger = EXTI_Trigger_Falling;
        exti.EXTI_LineCmd = ENABLE;
        EXTI_Init(&exti);
    }
}

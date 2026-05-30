#include "tx_driver.h"
#include "system_ctrl.h"
#include "Serial.h"

#define TX_SIG_PIN   GPIO_Pin_8
#define TX_DAMP_PIN  GPIO_Pin_3
#define PW_EN_PIN    GPIO_Pin_4

static int8_t  *code_ptr;
static uint16_t code_len;
static uint16_t code_index = 0;
static uint8_t  damp_cnt   = 0;

/* ---------------- GPIO 初始化 ---------------- */
static void TX_GPIO_Init(void)
{
    GPIO_InitTypeDef gpio;

    /* AFIO 时钟已在 main() 最开头开启，这里只开 GPIO 和 TIM1 */
    RCC_APB2PeriphClockCmd(
        RCC_APB2Periph_GPIOA |
        RCC_APB2Periph_GPIOB |
        RCC_APB2Periph_TIM1,
        ENABLE);

    /* PA8 → AF_PP，整个程序运行期间永远不改变这个模式 */
    gpio.GPIO_Pin   = TX_SIG_PIN;
    gpio.GPIO_Mode  = GPIO_Mode_AF_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOA, &gpio);

    /* PB3 DAMP, PB4 PW_EN */
    gpio.GPIO_Pin   = TX_DAMP_PIN | PW_EN_PIN;
    gpio.GPIO_Mode  = GPIO_Mode_Out_PP;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    GPIO_Init(GPIOB, &gpio);

    GPIO_SetBits(GPIOB, PW_EN_PIN);
    GPIO_ResetBits(GPIOB, TX_DAMP_PIN);
}

/* ---------------- 40kHz 载波 ---------------- */
static void TIM1_PWM_Init(void)
{
    TIM_TimeBaseInitTypeDef tim;
    TIM_OCInitTypeDef oc;

    tim.TIM_Prescaler       = 0;
    tim.TIM_CounterMode     = TIM_CounterMode_Up;
    tim.TIM_Period          = 1799;         /* 72MHz / 1800 = 40kHz */
    tim.TIM_ClockDivision   = TIM_CKD_DIV1;
    tim.TIM_RepetitionCounter = 0;
    TIM_TimeBaseInit(TIM1, &tim);

    TIM_OCStructInit(&oc);
    oc.TIM_OCMode      = TIM_OCMode_Inactive; /* 初始强制低电平，不输出载波 */
    oc.TIM_OutputState = TIM_OutputState_Enable;
    oc.TIM_Pulse       = 900;
    oc.TIM_OCPolarity  = TIM_OCPolarity_High;
    TIM_OC1Init(TIM1, &oc);

    TIM_OC1PreloadConfig(TIM1, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM1, ENABLE);
    TIM_CtrlPWMOutputs(TIM1, ENABLE);

    /* TIM1 一直运行，靠切换 OC 模式控制输出 */
    TIM_Cmd(TIM1, ENABLE);
}

/* ---------------- 500µs 码元时钟 ---------------- */
static void TIM3_Init(void)
{
    TIM_TimeBaseInitTypeDef tim;
    NVIC_InitTypeDef nvic;

    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);

    tim.TIM_Prescaler     = 71;
    tim.TIM_Period        = 499;            /* 1MHz / 500 = 2kHz → 500µs */
    tim.TIM_CounterMode   = TIM_CounterMode_Up;
    tim.TIM_ClockDivision = TIM_CKD_DIV1;
    TIM_TimeBaseInit(TIM3, &tim);
    TIM_ClearFlag(TIM3, TIM_FLAG_Update);

    TIM_ITConfig(TIM3, TIM_IT_Update, ENABLE);

    nvic.NVIC_IRQChannel                   = TIM3_IRQn;
    nvic.NVIC_IRQChannelCmd                = ENABLE;
    nvic.NVIC_IRQChannelPreemptionPriority = 1;
    nvic.NVIC_IRQChannelSubPriority        = 0;
    NVIC_Init(&nvic);
    /* TIM3 先不启动，等发射时再开 */
}

void TX_Init(void)
{
    TX_GPIO_Init();
    TIM1_PWM_Init();
    TIM3_Init();
    Serial_Printf("[TX] Init OK\r\n");
}

/* ---------------- 开始发送 ---------------- */
void TX_StartBPSK(int8_t *code, uint16_t len)
{
    code_ptr   = code;
    code_len   = len;
    code_index = 0;
    damp_cnt   = 0;

    /* 预设第 0 个码元极性 */
    if(code_ptr[0] == 1)
        TIM1->CCER &= ~TIM_CCER_CC1P;  /* 正相 */
    else
        TIM1->CCER |=  TIM_CCER_CC1P;  /* 反相 */

    /* 切换到 PWM 模式，开始输出载波 */
    TIM_SelectOCxM(TIM1, TIM_Channel_1, TIM_OCMode_PWM1);
    TIM_CCxCmd(TIM1, TIM_Channel_1, TIM_CCx_Enable);

    code_index = 1;

    /* 启动码元定时器 */
    TIM_SetCounter(TIM3, 0);
    TIM_Cmd(TIM3, ENABLE);
    
    Serial_Printf("[TX] BPSK start, len=%d\r\n", len);
}

/* ---------------- 码元中断 ---------------- */
void TIM3_IRQHandler(void)
{
    if(TIM_GetITStatus(TIM3, TIM_IT_Update) != RESET)
    {
        if(code_index < code_len)
        {
            if(code_ptr[code_index] == 1)
                TIM1->CCER &= ~TIM_CCER_CC1P;
            else
                TIM1->CCER |=  TIM_CCER_CC1P;
            code_index++;
        }
        else if(code_index == code_len && damp_cnt == 0)
        {
            TIM_SelectOCxM(TIM1, TIM_Channel_1, TIM_OCMode_Inactive);
            GPIO_SetBits(GPIOB, TX_DAMP_PIN);
            damp_cnt = 2;
        }
        else if(damp_cnt > 0)
        {
            damp_cnt--;
            if(damp_cnt == 0)
            {
                GPIO_ResetBits(GPIOB, TX_DAMP_PIN);
                TIM_Cmd(TIM3, DISABLE);
                System_TxFinished();
            }
        }
        TIM_ClearITPendingBit(TIM3, TIM_IT_Update);
    }
}


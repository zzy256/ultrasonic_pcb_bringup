#ifndef __ADS8588_H
#define __ADS8588_H

#include "stm32f10x.h"

#define SAMPLE_FRAME_NUM 1000
/*
------------------------------------------------
控制引脚定义
------------------------------------------------
*/

// ads8588.h 里补充这两行
extern volatile uint32_t ADC_OverrunCount;
extern volatile uint8_t  ADC_ReadDone;

#define CONVST_PIN GPIO_Pin_0
#define BUSY_PIN   GPIO_Pin_1
#define RD_PIN     GPIO_Pin_5
#define CS_PIN     GPIO_Pin_6

#define CONVST_HIGH() GPIOB->BSRR = CONVST_PIN
#define CONVST_LOW()  GPIOB->BRR  = CONVST_PIN

#define RD_HIGH() GPIOB->BSRR = RD_PIN
#define RD_LOW()  GPIOB->BRR  = RD_PIN

#define CS_HIGH() GPIOB->BSRR = CS_PIN
#define CS_LOW()  GPIOB->BRR  = CS_PIN

typedef struct
{
    uint16_t ch[8];
}ADS_Frame;

extern volatile uint8_t ADC_Done;

extern ADS_Frame ADS_Buffer[SAMPLE_FRAME_NUM];
extern volatile uint16_t ADS_WriteIndex;
extern volatile uint8_t ADC_Running;

void ADS8588_Init(void);
void ADS8588_ReadFrame(void);
void ADS8588_StartSampling(void);
void ADS8588_SendBuffer(void);


#endif



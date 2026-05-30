#ifndef __TX_DRIVER_H
#define __TX_DRIVER_H

#include "stm32f10x.h"

#define TX_CODE_LEN 4

void TX_Init(void);
void TX_StartBPSK(int8_t *code, uint16_t len);

#endif


#ifndef __SYSTEM_CTRL_H
#define __SYSTEM_CTRL_H

#include "stm32f10x.h"

extern volatile uint8_t System_Busy;
void System_StartTx(void);
void System_TxFinished(void);

#endif


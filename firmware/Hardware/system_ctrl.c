#include "system_ctrl.h"
#include "tx_driver.h"
#include "ads8588.h"
#include "Serial.h"

volatile uint8_t System_Busy = 0;
/*
BPSK编码
*/

static int8_t code[4] = {1,-1,-1,1};

/*
启动发送
*/

void System_StartTx(void)
{
    Serial_Printf("[SYS] StartTx\r\n");
    TX_StartBPSK(code,4);
}

/*
TX结束后调用
*/


void System_TxFinished(void)
{
    Serial_Printf("[TX] Damp done, start sampling\r\n");
    Serial_Printf("[SYS] TxFinished, starting ADC\r\n");
    ADS8588_StartSampling();
}

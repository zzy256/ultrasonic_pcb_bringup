#include "stm32f10x.h"
#include "tx_driver.h"
#include "ads8588.h"
#include "key.h"
#include "system_ctrl.h"
#include "Serial.h"



int main(void)
{
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_AFIO, ENABLE);
    GPIO_PinRemapConfig(GPIO_Remap_SWJ_JTAGDisable, ENABLE);

    Serial_Init();
    Serial_Printf("=== Boot OK ===\r\n");

    ADS8588_Init();
    TX_Init();
    KEY_Init();

    Serial_Printf("[SYS] All init done, waiting for key or serial 's'\r\n");

    while(1)
    {
        /* 串口命令触发：收到字符 's' 启动流程 */
        if(Serial_GetRxFlag())
        {
            uint8_t cmd = Serial_GetRxData();
            if(cmd == 's' || cmd == 'S')
            {
                if(System_Busy == 0)
                {
                    Serial_Printf("Serial CMD: start\r\n");
                    System_Busy = 1;
                    System_StartTx();
                }
                else
                {
                    Serial_Printf("System is Busy! Ignored.\r\n");
                }
            }
        }

        if(ADC_Done)
        {
            ADC_Done = 0;
            Serial_Printf("[SYS] ADC done, sending %d frames\r\n", SAMPLE_FRAME_NUM);
            ADS8588_SendBuffer();
            Serial_Printf("[SYS] Send finish, system unlocked\r\n");
            System_Busy = 0;
        }
    }
}

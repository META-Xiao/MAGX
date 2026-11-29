# GPIO 17 LED 0 RX
# GPIO 18 LED 1 TX
# GPIO 19 LED 2 MODE

from machine import Pin, PWM
import time

def cal(duty: float) -> int :
    # 0% = 0
    # 50% = 32768
    # 100% = 65535 = ((1<<16)-1)
    t=1-duty
    return int(t * 65535)

RX = PWM(Pin(17))
TX = PWM(Pin(18))
MODE = PWM(Pin(19))

RX.freq(1000)
TX.freq(1000)
MODE.freq(1000)

t=0.1

while(1):

    RX.duty_u16(cal(t))
    TX.duty_u16(cal(t))
    MODE.duty_u16(cal(t))

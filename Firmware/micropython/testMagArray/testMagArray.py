"""Scan the 6x9 QMC6309 matrix on MAGX with MicroPython SoftI2C."""

from machine import Pin, SoftI2C, mem32
from time import sleep_ms, sleep_us, ticks_diff, ticks_us

SCL_GPIOS = (14, 13, 12, 11, 10, 9)
SDA_GPIOS = (4, 5, 3, 2, 1, 0, 6, 7, 8)
ROW_FIRST_REFS = (5, 14, 23, 32, 41, 51)  # U50 is the sensor LDO.
ADDRESS = 0x7C
CHIP_ID_REG = 0x00
CHIP_ID = 0x90
I2C_FREQ = 200_000
I2C_TIMEOUT_US = 5000
RECOVERY_HALF_PERIOD_US = 20
LINE_CHECK_SECONDS = 5


def check_released_lines(scls, sdas):
    for pin in sdas + scls:
        pin.value(1)
    sleep_ms(20)
    print("\nLINE CHECK: all SCL/SDA lines released; 1=HIGH, 0=LOW.")
    # RP2350 SIO GPIO_OE, PADS_BANK0, and IO_BANK0 registers.
    oe = mem32[0xD0000030]
    for gpio, pin in zip(SCL_GPIOS + SDA_GPIOS, scls + sdas):
        pad = mem32[0x40038004 + 4 * gpio]
        status = mem32[0x40028000 + 8 * gpio]
        ctrl = mem32[0x40028004 + 8 * gpio]
        print("  GP%d IN=%d OE=%d PAD=%03X CTRL=%08X STATUS=%08X" %
              (gpio, pin.value(), (oe >> gpio) & 1, pad, ctrl, status))
    print("HOLD %ds: measure RN1.8 (SCL0), RN1.7 (SCL1), RN1.1 (3V3M), and 3V3S to GND." %
          LINE_CHECK_SECONDS)
    for second in range(1, LINE_CHECK_SECONDS + 1):
        levels = " ".join(str(pin.value()) for pin in scls)
        print("  released SCL0..5: %s (%d/%ds)" % (levels, second, LINE_CHECK_SECONDS))
        sleep_ms(1000)
    for scl in scls:
        scl.value(0)


def wait_clock_high(scl):
    scl.value(1)
    start = ticks_us()
    while not scl.value():
        if ticks_diff(ticks_us(), start) >= I2C_TIMEOUT_US:
            raise OSError("SCL held LOW")
    sleep_us(RECOVERY_HALF_PERIOD_US)


def read_id(scl, sda, row_buses, col, buffer):
    # Only this row may clock; all other SCL pins stay parked low.
    try:
        wait_clock_high(scl)
        if not sda.value():
            raise OSError("SDA held LOW before START")
        bus = row_buses[col]
        if bus is None:
            # The constructor configures the pins and sends a STOP.
            bus = SoftI2C(scl=scl, sda=sda, freq=I2C_FREQ, timeout=I2C_TIMEOUT_US)
            row_buses[col] = bus
        bus.readfrom_mem_into(ADDRESS, CHIP_ID_REG, buffer)
        return buffer[0]
    except OSError:
        row_buses[col] = None
        raise
    finally:
        scl.value(0)
        sda.value(1)


def recover_row(scl, sdas):
    try:
        for _ in range(9):
            wait_clock_high(scl)
            scl.value(0)
            sleep_us(RECOVERY_HALF_PERIOD_US)
        # Issue STOP on each column of this row.
        for sda in sdas:
            sda.value(0)
        sleep_us(RECOVERY_HALF_PERIOD_US)
        wait_clock_high(scl)
        for sda in sdas:
            sda.value(1)
        sleep_us(RECOVERY_HALF_PERIOD_US)
    except OSError:
        pass  # Report the failure on the next read attempt.
    finally:
        scl.value(0)
        for sda in sdas:
            sda.value(1)


def scan(scls, sdas, buses, buffer, round_number):
    online = 0
    retries = 0
    problems = []
    rows = []
    started = ticks_us()
    for row, scl in enumerate(scls):
        cells = []
        row_buses = buses[row]
        for col, sda in enumerate(sdas):
            ref = "U%d" % (ROW_FIRST_REFS[row] + col)
            try:
                try:
                    chip_id = read_id(scl, sda, row_buses, col, buffer)
                except OSError:
                    retries += 1
                    recover_row(scl, sdas)
                    chip_id = read_id(scl, sda, row_buses, col, buffer)
            except OSError as exc:
                cells.append(" -- ")
                problems.append((ref, row, col, str(exc)))
            else:
                if chip_id == CHIP_ID:
                    cells.append("%-4s" % ref)
                    online += 1
                else:
                    cells.append(" ?%02X" % chip_id)
                    problems.append((ref, row, col, "unexpected ID 0x%02X" % chip_id))
        rows.append(cells)
    elapsed_us = ticks_diff(ticks_us(), started)

    print("\nScan %d       %s" % (round_number, "  ".join(
        "SDA%d" % col for col in range(len(sdas)))))
    for row, cells in enumerate(rows):
        print("SCL%d/GP%-2d   %s" % (row, SCL_GPIOS[row], "  ".join(cells)))
    print("Online: %d/54; address=0x7C, ID[0x00]=0x90" % online)
    print("Scan time: %d.%03d ms" % divmod(elapsed_us, 1000))
    print("Retries: %d" % retries)
    for ref, row, col, problem in problems:
        print("  %s SCL%d/GP%d SDA%d/GP%d: %s" %
              (ref, row, SCL_GPIOS[row], col, SDA_GPIOS[col], problem))


def main():
    scls = [Pin(gpio, Pin.OPEN_DRAIN, value=0) for gpio in SCL_GPIOS]
    sdas = [Pin(gpio, Pin.OPEN_DRAIN, value=1) for gpio in SDA_GPIOS]
    buses = [[None] * len(sdas) for _ in scls]
    buffer = bytearray(1)
    try:
        print("MAGX QMC6309 matrix scanner; SoftI2C; Ctrl+C to stop.")
        sleep_ms(50)
        check_released_lines(scls, sdas)
        for scl in scls:
            recover_row(scl, sdas)
        round_number = 0
        while True:
            round_number += 1
            scan(scls, sdas, buses, buffer, round_number)
            sleep_ms(1000)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        for pin in sdas + scls:
            pin.value(1)


if __name__ == "__main__":
    main()

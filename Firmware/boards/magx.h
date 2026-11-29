// RP2350A, 12 MHz crystal, Winbond W25Q64JVSSIQ (64 Mbit / 8 MiB).
// Also parsed by the SDK CMake board loader: preprocessor directives only.
#ifndef MAGX_BOARD_H
#define MAGX_BOARD_H

pico_board_cmake_set(PICO_PLATFORM, rp2350)
#define PICO_RP2350A 1
#define PICO_XOSC_FREQ_HZ 12000000
// Used by the optional W25Q64JVSSIQ Quad I/O setup; default builds use boot ROM probing.
#ifndef PICO_FLASH_SPI_CLKDIV
#define PICO_FLASH_SPI_CLKDIV 4
#endif
pico_board_cmake_set_default(PICO_FLASH_SIZE_BYTES, 8388608)
#ifndef PICO_FLASH_SIZE_BYTES
#define PICO_FLASH_SIZE_BYTES 8388608
#endif
pico_board_cmake_set_default(PICO_RP2350_A2_SUPPORTED, 1)
#ifndef PICO_RP2350_A2_SUPPORTED
#define PICO_RP2350_A2_SUPPORTED 1
#endif
// Do not inherit Pico LED/UART/SMPS defaults: these pins have other uses.
#endif

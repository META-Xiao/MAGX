#include "pico/asm_helper.S"
#include "hardware/regs/addressmap.h"
#include "hardware/regs/qmi.h"

// W25Q64JV Rev. J, Fast Read Quad I/O: serial EBh prefix, quad address,
// mode byte FFh, four dummy clocks, then quad data. The -IQ part has QE fixed to 1.
#define FLASH_RCMD (0xeb << QMI_M0_RCMD_PREFIX_LSB | 0xff << QMI_M0_RCMD_SUFFIX_LSB)
#define FLASH_RFMT ( \
    QMI_M0_RFMT_PREFIX_LEN_VALUE_8 << QMI_M0_RFMT_PREFIX_LEN_LSB | \
    QMI_M0_RFMT_ADDR_WIDTH_VALUE_Q << QMI_M0_RFMT_ADDR_WIDTH_LSB | \
    QMI_M0_RFMT_SUFFIX_LEN_VALUE_8 << QMI_M0_RFMT_SUFFIX_LEN_LSB | \
    QMI_M0_RFMT_SUFFIX_WIDTH_VALUE_Q << QMI_M0_RFMT_SUFFIX_WIDTH_LSB | \
    QMI_M0_RFMT_DUMMY_LEN_VALUE_16 << QMI_M0_RFMT_DUMMY_LEN_LSB | \
    QMI_M0_RFMT_DUMMY_WIDTH_VALUE_Q << QMI_M0_RFMT_DUMMY_WIDTH_LSB | \
    QMI_M0_RFMT_DATA_WIDTH_VALUE_Q << QMI_M0_RFMT_DATA_WIDTH_LSB)
#define FLASH_TIMING ( \
    1 << QMI_M0_TIMING_COOLDOWN_LSB | \
    2 << QMI_M0_TIMING_RXDELAY_LSB | \
    PICO_FLASH_SPI_CLKDIV << QMI_M0_TIMING_CLKDIV_LSB)

pico_default_asm_setup
.section .text
regular_func _stage2_boot
    // The SDK calls this from SRAM; no commandless mode or status writes are needed.
#ifdef __riscv
    li a3, XIP_QMI_BASE
    li a0, FLASH_TIMING
    sw a0, QMI_M0_TIMING_OFFSET(a3)
    li a0, FLASH_RCMD
    sw a0, QMI_M0_RCMD_OFFSET(a3)
    li a0, FLASH_RFMT
    sw a0, QMI_M0_RFMT_OFFSET(a3)
    ret
#else
    ldr r3, =XIP_QMI_BASE
    ldr r0, =FLASH_TIMING
    str r0, [r3, #QMI_M0_TIMING_OFFSET]
    ldr r0, =FLASH_RCMD
    str r0, [r3, #QMI_M0_RCMD_OFFSET]
    ldr r0, =FLASH_RFMT
    str r0, [r3, #QMI_M0_RFMT_OFFSET]
    bx lr
    .ltorg
#endif

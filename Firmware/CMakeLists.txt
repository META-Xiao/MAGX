# Generated Cmake Pico project file

cmake_minimum_required(VERSION 3.13)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# Initialise pico_sdk from installed location
# (note this can come from environment, CMake cache etc)

# == DO NOT EDIT THE FOLLOWING LINES for the Raspberry Pi Pico VS Code Extension to work ==
if(WIN32)
    set(USERHOME $ENV{USERPROFILE})
else()
    set(USERHOME $ENV{HOME})
endif()
set(sdkVersion 2.2.0)
set(toolchainVersion 14_2_Rel1)
set(picotoolVersion 2.2.0-a4)
set(picoVscode ${USERHOME}/.pico-sdk/cmake/pico-vscode.cmake)
if (EXISTS ${picoVscode})
    include(${picoVscode})
endif()
# ====================================================================================
set(PICO_BOARD magx CACHE STRING "Board type" FORCE)
set(PICO_BOARD_HEADER_DIRS "${CMAKE_CURRENT_LIST_DIR}/boards" CACHE STRING "Custom board headers" FORCE)

# Pull in Raspberry Pi Pico SDK (must be before project)
include(pico_sdk_import.cmake)

project(MAGX C CXX ASM)

# Initialise the Raspberry Pi Pico SDK
pico_sdk_init()

add_executable(MAGX MAGX.cpp heatmap.cpp screen.cpp)
set(MAGX_LCD_X_OFFSET 0 CACHE STRING "ST7789 column offset for the 240x240 panel")
set(MAGX_LCD_Y_OFFSET 80 CACHE STRING "ST7789 row offset for the 240x240 panel")
set(MAGX_LCD_MADCTL 0x00 CACHE STRING "ST7789 scan direction and color order (MADCTL)")
set(MAGX_LCD_SPI_HZ 12500000 CACHE STRING "LCD SPI clock limit when drawing the heatmap")
target_compile_definitions(MAGX PRIVATE MAGX_LCD_X_OFFSET=${MAGX_LCD_X_OFFSET}
                                        MAGX_LCD_Y_OFFSET=${MAGX_LCD_Y_OFFSET}
                                        MAGX_LCD_MADCTL=${MAGX_LCD_MADCTL}
                                        MAGX_LCD_SPI_HZ=${MAGX_LCD_SPI_HZ})
option(MAGX_FLASH_QUAD_XIP "Enable W25Q64JVSSIQ-specific Quad I/O reads after boot" OFF)
if (MAGX_FLASH_QUAD_XIP)
    pico_define_boot_stage2(magx_quad_xip ${CMAKE_CURRENT_LIST_DIR}/boards/boot2_w25q64jvssiq.S)
    pico_set_boot_stage2(MAGX magx_quad_xip)
    target_compile_definitions(MAGX PRIVATE PICO_EMBED_XIP_SETUP=1)
endif()
pico_generate_pio_header(MAGX ${CMAKE_CURRENT_LIST_DIR}/matrix.pio)
target_link_libraries(MAGX PRIVATE pico_stdlib pico_multicore hardware_pio hardware_dma hardware_clocks hardware_spi)
pico_enable_stdio_uart(MAGX 0)
pico_enable_stdio_usb(MAGX 1)
target_compile_definitions(MAGX PRIVATE PICO_STDIO_USB_STDOUT_TIMEOUT_US=2000)
target_compile_options(MAGX PRIVATE -Wall -Wextra -Werror)
pico_add_extra_outputs(MAGX)

add_executable(MAGX_LCD_TEST lcd_test.cpp)
target_link_libraries(MAGX_LCD_TEST PRIVATE pico_stdlib hardware_spi)
pico_enable_stdio_uart(MAGX_LCD_TEST 0)
pico_enable_stdio_usb(MAGX_LCD_TEST 1)
target_compile_definitions(MAGX_LCD_TEST PRIVATE PICO_STDIO_USB_STDOUT_TIMEOUT_US=2000)
target_compile_options(MAGX_LCD_TEST PRIVATE -Wall -Wextra -Werror)
pico_add_extra_outputs(MAGX_LCD_TEST)


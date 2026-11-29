# MAGX 固件

## 功能

固件运行在 RP2350 上，扫描 6×9 个 QMC6309 磁传感器，读取 54 个探头的三轴磁场数据，并通过 USB 发送给 `Application` 上位机。同时驱动 ST7789 屏幕显示磁场热图和有效探头数量。

`micropython/testMagArray/` 中的 MicroPython 程序仅用于传感器排查和实验采样，不是上位机通信所必需的固件。

## 通信

- 使用 RP2350 原生 USB CDC 串口，固件关闭硬件 UART，因此不需要设置波特率。
- 上位机发送 ASCII 字符 `S` 开始连续发送，发送 `X` 停止发送。
- 固件约每 6.667 ms 发送一帧，主协议为 `MXF2`，每帧固定 396 字节，所有整数均为小端序。

帧格式如下：

| 偏移 | 长度 | 内容 |
| ---: | ---: | --- |
| 0 | 4 | ASCII `MXF2` |
| 4 | 4 | 帧序号 |
| 8 | 4 | 运行时间，单位 us |
| 12 | 1 | 基线阶段：0 表示前 20 秒，1 表示基线阶段结束 |
| 13 | 1 | 启动时检测到的传感器数量 |
| 14 | 54 | 传感器故障标志，按行优先排列 |
| 68 | 324 | 54 组 XYZ 数据，每轴为有符号 16 位整数 |
| 392 | 4 | 前 392 字节的 CRC-32 |

XYZ 原始值由 `Application` 按 0.1 uT 转换。上位机的协议解析位于 `Application/protocol.js`。

## Pin 设定

### 磁传感器矩阵

矩阵由 PIO0 和 DMA 驱动，QMC6309 的 I2C 地址为 `0x7C`。

| 信号 | GPIO |
| --- | --- |
| SCL 行 0~5 | GP14、GP13、GP12、GP11、GP10、GP9 |
| SDA 列 0~8 | GP4、GP5、GP3、GP2、GP1、GP0、GP6、GP7、GP8 |

### ST7789 屏幕

屏幕使用 SPI1，只写屏幕，不使用 MISO。

| 信号 | GPIO |
| --- | --- |
| 背光 BL | GP20 |
| 片选 CS | GP21 |
| 数据/命令 DC | GP22 |
| 复位 RST | GP23 |
| SPI1 SCK | GP26 |
| SPI1 MOSI | GP27 |

## 编译

需要 Raspberry Pi Pico SDK、CMake 和 ARM GCC 工具链：

```powershell
cmake -S . -B build
cmake --build build --config Release
```

主固件输出为 `build/MAGX.uf2`。`MAGX_LCD_TEST` 是可选的屏幕测试程序。

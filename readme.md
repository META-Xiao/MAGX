# MAGX 磁场相机

## 项目简介

MAGX（Magnetic Camera）是一套用于磁场可视化和磁场测量的开源硬件与软件方案。项目复刻并扩展了 [Aiano/LocateMagnet](https://github.com/Aiano/LocateMagnet) 的磁场矩阵思路，将原方案的主控升级为 **Raspberry Pi RP2350**，扩展传感器矩阵范围，重新设计为两层 PCB，并完成了配套外壳、装配结构、固件和桌面上位机。

当前版本已经完成 PCB、外壳、固件和上位机的主要开发，可以通过磁场相机实时观察磁场分布，并完成传感器阵列的准确标定。后续计划继续开发电磁笔部分，用于探索磁场阵列在定位、交互输入和磁场识别方面的应用。


> **注意**：由于传感器密度以及qmc6309量程的原因，实际显示质量可能不如市面上的磁显影纸，但是该项目可以测量出当前的磁感强度，以及平面上的磁场方向

## 原理解析（硬件）

MAGX 主要由以下部分组成：磁传感器矩阵、RP2350 主控板、显示/扩展板、USB 通信接口、桌面上位机和机械外壳。[磁场相机/磁力笔 - 立创开源硬件平台](https://oshwhub.com/zelong_xiao/project_sedoxttw?jspm=hub.cg.nr.gc&jlc_vid=ElMIUVQCRAMIAVJWEVJbBgIDQVNWBFAHQQVWUFNXE1IxVlNfQllYUlxUQFldVzsOAxUeFF5JWA4dDxMOAgNABAsLWBEBFBAVWFNbAlRURwNdBVFWFVUKVAVfE1QNVwZVRVkPAwBVEVlaOAwSAxEdXUtJGBIGEAwTFU8NCAlZHQxTDxEEWQYJHw%3D%3D)

磁传感器矩阵（I2C矩阵、类似键盘行列编码的思想）对平面内多个位置的三轴磁感应强度进行采样。固件负责按行扫描传感器、检查设备状态、处理读取异常并打包数据；上位机接收数据后进行基线扣除、插值（这里最好使用径向插值）和可视化，最终得到磁场强度分布以及各采样点的磁场方向。

本项目在 [Aiano/LocateMagnet](https://github.com/Aiano/LocateMagnet) 的磁场矩阵思路基础上进行了工程化扩展，主要变化包括：

- 将主控平台改为 RP2350。
- 扩展磁传感器矩阵范围，并重新规划扫描和通信结构。
- 重新设计两层 PCB，完成传感器板、主控板和扩展板之间的装配关系。
- 设计与 PCB 匹配的外壳、校准板和装配结构。


打样（焊）板子时候的注意：

1. 推荐使用4层板沉金工艺！排针和排母先别焊，我这里使用的是短排针和短排母，规格P 2.54mm 排针H7.5 mm 排母H3.5mm（这里指排母的塑料高度）
2. WLCSP的封装很小，焊接推荐使用加热台。先把主控部分焊好，然后在传感器焊盘上挤一点点锡膏，让锡膏融化变成一个锡球，滚动锡球将很小部分锡附着在焊盘上，然后去掉锡球；冷却，将传感器摆放到正确位置上（一定要注意方向），小心放到加热台上加热，轻微（非常小心）触动芯片，如果有轻微回弹大概率就焊好了
3. typeC接口旁边有两个自恢复保险丝，加热焊接时间不要太久，我就焊坏了4个，建议多买些备份

## 软件代码

代码按功能分布在以下目录：

- [Firmware](Firmware/)：RP2350 固件、MicroPython 扫描脚本、PIO 扫描实验和固件测试。
- [Application](Application/)：Windows Electron 桌面上位机、磁场插值、三维显示、串口协议和自动化测试。
- [Hardware](Hardware/)：嘉立创 EPRO 硬件工程。
- [Assembly](Assembly/)：FreeCAD 外壳、校准板、开关帽、装配模型和打印输出文件。

### 运行上位机

在 Windows 上需要 Node.js 22.12 或更新版本：

```powershell
cd Application
npm ci
npm start
```

不连接硬件时可以运行演示模式：

```powershell
npm run demo
```

运行测试：

```powershell
npm test
```

固件编译和烧录说明请参见 [Firmware/README.md](Firmware/README.md)，上位机行为和串口协议说明请参见 [Application/README.md](Application/README.md)。


## 装配以及实物

装配预览：

<img src="Image/Assembly.jpg" alt="MAGX 装配图" style="zoom:100%;" />

装配实际效果：

<img src="Image/AssemblyReal.jpg" alt="MAGX 装配图" style="zoom:100%;" />

屏幕效果（这里我之前画反了屏幕分装，新版的PCB是对的，目前仍在打样）：

<img src="Image/Screen.jpg" alt="MAGX 装配图" style="zoom:100%;" />

上位机效果：

<img src="Image/hostVeiwShow.jpg" alt="MAGX 装配图" style="zoom:100%;" />

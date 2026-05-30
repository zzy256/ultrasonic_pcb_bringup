# STM32 串口工具

一款面向 STM32 调试场景的 PyQt6 串口上位机，支持触发式 ADC 采集、8 通道波形显示、文本日志查看、最新一帧统计和 CSV/PNG 导出。

## 项目定位

这个项目不是通用串口终端，而是围绕 STM32 调试流程设计的混合调试台。它保留了通用串口调试能力，同时对 `plot_adc.py` 的 ADC 协议和波形查看流程做了兼容和增强。

## 核心能力

- 串口端口刷新、连接、断开
- 发送普通文本命令
- 一键触发采样命令 `s`
- 解析 STM32 返回的 8 通道 ADC 帧
- 将采样结果按毫伏显示在波形区和统计表中
- 识别串口文本日志中的 `rate=xxxHz`
- 导出当前采样帧为 CSV
- 导出当前波形为 PNG

## 协议基线

以下参数与 STM32 端约定保持一致：

- 帧头：`AA 55`
- 帧尾：`55 AA`
- 通道数：8
- 每帧采样点数：1000
- 负载字节数：16000
- 触发命令：`s`
- 默认串口：`COM3`
- 默认波特率：`115200`
- 电压范围：`+-5V`

> **关于"帧"的术语**：本文档与 UI 代码中的"一帧"= **传输帧** = 一次触发回传的完整数据包
> （1000 个时间点 × 8 通道 = 16000 字节负载）。
> STM32 固件内部还有一个"**采集帧**" = 一次 CONVST 同时读到的 8 通道快照（16 字节）；
> 一次传输帧 = 1000 个采集帧串接而成。两者不要混淆。

## 界面结构

- 顶部工具栏：串口选择、波特率、刷新、连接、触发、导出
- 左侧主视图：8 通道波形
- 右侧面板：串口日志和最近一帧统计
- 底部输入区：手动命令发送

## 运行环境

项目使用 Miniconda 管理独立环境，环境目录位于本目录（`host/`）下的 `.conda`。

> 注意：整理成统一工程时 **`.conda` 环境未被复制**（conda 环境内含绝对路径，搬目录后必坏）。
> 首次使用请先按下方「环境更新 / 首次创建」用 `environment.yml` 在本目录重建环境。

依赖：

- `PyQt6`
- `pyqtgraph`
- `pyserial`
- `numpy`

## 运行方式

在项目根目录下执行：

```powershell
& ".\.conda\python.exe" ".\main.py"
```

如果环境已经激活，也可以直接运行：

```powershell
python .\main.py
```

## 测试方式

```powershell
& ".\.conda\python.exe" -m pytest -q
```

## 环境更新 / 首次创建

> 本机 conda 对 Anaconda `defaults` 频道开了 ToS 拦截，直接 `conda env update -f environment.yml`
> 会报 `CondaToSNonInteractiveError`。用 `--override-channels -c conda-forge` 只走 conda-forge
> 即可绕过（依赖清单仍以 `environment.yml` 为准）：

```powershell
& "D:\Tools\miniconda3\Scripts\conda.exe" create --prefix "D:\Projects\ultrasonic_pcb_bringup\host\.conda" --override-channels -c conda-forge --yes python=3.12 pyqt6 pyqtgraph pyserial numpy pytest
```

## 目录结构

- `main.py`：程序入口
- `app/adc_protocol.py`：协议解析、帧搜索、统计计算
- `app/serial_worker.py`：串口线程、缓冲区处理、文本和二进制分流
- `app/waveform_view.py`：8 通道波形绘制
- `app/exporters.py`：CSV 和 PNG 导出
- `app/main_window.py`：主窗口和界面逻辑
- `tests/`：协议和串口解析测试

## 硬件接入流程

1. 连接 STM32 板卡的串口。
2. 选择对应的串口号和波特率。
3. 点击“连接”。
4. 点击“触发 s”请求一帧采样。
5. 等待完整 ADC 帧返回。
6. 检查波形和统计表。
7. 需要时导出 CSV 或 PNG。

## 维护建议

- 协议字段不要随意改动，尤其是帧头、帧尾和帧长度。
- 如果 STM32 端采样率变化，尽量通过串口文本中的 `rate=xxxHz` 同步给上位机。
- 新功能优先保持“触发采样 + 单帧解析”的稳定主链路，再考虑连续刷新模式。

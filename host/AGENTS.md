# 工程背景 — 给 AI 代理读

> **本文档面向任何在本工程上工作的 AI 代理**（Codex / Claude Code / Cursor / 其他）。
> 它补全了 `README.md` 和源码注释里看不到的"为什么"——本工程不是一个孤立的串口工具，
> 它的所有协议常量、量程、字节序、采样窗口大小都"绑死"在另一台 STM32+ADS8588S 板子上。
>
> **在你做任何改动之前，请按 §0 的指引把背景读全。**

---

## 0. 你必须先做的事

1. **先读 [`REVIEW.md`](./REVIEW.md)**：完整的代码审查与 bug 修复记录（D1 量程、D2 字节序、U2 关串口竞态、U3 代码风味、F1–F4 固件侧问题）。**所有标了"✅ 已修复"的项不要回滚或重做**；新发现问题请按那个格式追加。
2. **必要时去读硬件那一侧**：固件与硬件文档现在和本工程同属一个仓库（`ultrasonic_pcb_bringup/`）——固件在 `../firmware/`，硬件文档与数据手册在 `../docs/`。重点文件：
   - `../docs/工程说明.md`：硬件流程、引脚映射、ADS8588 时序、采集帧 vs 传输帧、V1/V2 固件区别。
   - `../docs/数据线与字节序验证方案.md`：上位机如何对照固件协议做真机端到端验证。
   - `../firmware/Hardware/ads8588.c`：固件如何打包发送（协议的"发送端实现"）。
   - `../firmware/Hardware/Serial.c`：固件如何收 `'s'` 命令、如何打印日志。
   - `../docs/ads8588s.pdf`：TI ADS8588S 数据手册（量程、基准、引脚等以它为准）。

   **你不需要改固件**，但理解它的行为是你做出正确判断的前提。任何与"协议"相关的修改都要先确认固件那一侧。

3. **跑测试**：

   ```powershell
   cd D:\Projects\ultrasonic_pcb_bringup\host
   & ".\.conda\python.exe" -m pytest -q
   ```

   期望 `14 passed`。

4. **离屏冒烟测试**（无需真机）：

   ```powershell
   $env:QT_QPA_PLATFORM='offscreen'
   & ".\.conda\python.exe" -c "import os,tempfile; from PyQt6.QtWidgets import QApplication; from app.main_window import MainWindow; from app.adc_protocol import build_synthetic_frame, parse_frame, find_frame; from app.exporters import save_frame_csv; app=QApplication([]); w=MainWindow(); p,_=find_frame(bytearray(build_synthetic_frame())); f=parse_frame(p); w.on_frame_received(f,200000); save_frame_csv(os.path.join(tempfile.gettempdir(),'smoke.csv'),f,200000); w._worker_thread.quit(); w._worker_thread.wait(1000); print('SMOKE OK')"
   ```

---

## 1. 这个工程是什么

- **名字**：`stm32_serial_tool`
- **角色**：一台 **STM32F103C8 + ADS8588S 16 位 8 通道同步采样 ADC** 实验台的 **PC 上位机 UI**。
- **技术栈**：PyQt6 + pyqtgraph + pyserial + numpy。环境为项目根目录 `.conda\`（conda env）。
- **起源**：最初只有一个简单脚本 `plot_adc.py`（在硬件测试工程目录下）。后来交给 Codex"把它做成 UI"，但 Codex 当时**只看到 `plot_adc.py`，没有看到任何硬件背景或固件**——这就是本文档存在的原因。

## 2. 上位机服务的硬件系统

| 项 | 值 |
|---|---|
| 主控 MCU | STM32F103C8（"Blue Pill"），Cortex-M3，**小端架构** |
| ADC | TI **ADS8588S**，16 位、8 通道、同步采样、并口/SPI |
| 输入量程 | **±5 V**（已确认：板上 `RANGE` 脚接地，datasheet §8.4.1.2） |
| 基准 | 固定 **2.5 V**（内部或外部，不可任意改） |
| 采样率 | 标称 200 kSPS（V2 固件采用 BUSY 链式全速采样，**实测速率经串口回传给上位机**） |
| 一次"采集" | **1000 帧 × 8 通道**（4 码元 BPSK → DAMP → 立即采集） |
| TX 部分（信号源） | 40 kHz 载波 + BPSK 编码 `{1,-1,-1,1}`，500 µs 码元 |

固件源码（不要在本工程里改它）：`../firmware/`（本仓库内，Keil uVision 工程，源自硬件测试代码V2）。

## 3. 协议（必须严格匹配固件）

### 串口
- 波特率 **115200，8N1**；默认端口 **COM3**（可改）。
- 文本日志与二进制帧**混在同一条流里**——`SerialWorker` 必须区分。

### 触发
- ASCII 字符 **`'s'`**（大小写都接受）。固件收到后跑一次完整"发射→采集→回传"。
- 板上也有一个按键 PA11，触发等价。

### 数据帧（传输帧）
```
0xAA 0x55 │ 1000 帧 × 8 通道 × 2 字节 = 16000 字节负载 │ 0x55 0xAA
帧头              小端 uint16、按 int16 解释                帧尾
                总长 16004 字节，@115200 ≈ 1.4 秒回传完
```

### 文本日志中的元信息
- 固件 V2 在采集结束时打印 `[ADC] Sampling done, overrun=…, time=…us, rate=XXXXHz`。
- UI 用正则提取 `rate=XXXXHz` 来**校准时间轴**。
- V1 固件**不打 `rate`**——必须能回退到默认 200000 Hz。

## 4. 量程与电压换算（最容易踩坑的地方）

```python
V = int16(code) / 32768 × VREF
# VREF = 5.0  (±5 V 量程)
```

- 配置在 `app/config.py: DEFAULT_VREF = 5.0`。
- ADS8588S 的"VREF"实际是**正满量程 PFS**，不是芯片内部 2.5V 基准。两者关系：`PFS = 4 × Vref(±10V 模式)` 或 `PFS = 2 × Vref(±5V 模式)`。
- **不要把 VREF 当成"接什么电压就按什么算"的可调旋钮**——ADS8588S 只有 ±10V 和 ±5V 两挡，本板是 ±5V。

详细推导见 `REVIEW.md §2.1` 与 `../docs/工程说明.md`。

## 5. 字节序（已修过一次的坑，**不要踩回去**）

- STM32 是小端，把 `uint16_t ch[8]` 结构体**原样 memcpy** 到串口 → **线上每个 uint16 是小端**（低字节在前）。
- 上位机所有 `struct.unpack`/`np.frombuffer` 必须用 **`<`**（小端）：`<H` / `<h` / `<u2` / `<i2`。
- 历史曾经用 `>`（大端），导致数值被字节交换。修复记录见 `REVIEW.md §2.2`。
- **如果你写新代码涉及字节解析，必须用 `<`**。如果测试合成数据，构造端要和解析端一致（都用 `<`）。

## 6. 项目结构

```
stm32_serial_tool/
├── AGENTS.md            ← 本文档（agent 入口）
├── CLAUDE.md            ← Claude Code 用，指回 AGENTS.md + REVIEW.md
├── README.md            ← 面向终端用户的简短说明
├── REVIEW.md            ← 代码审查与 bug 修复记录（含 D1/D2/U2/U3 等）
├── environment.yml      ← conda 环境定义
├── main.py              ← 程序入口
├── app/
│   ├── config.py             ← 协议常量与默认值（HEADER/FOOTER/CHANNELS/FRAMES/VREF/...）
│   ├── adc_protocol.py       ← 帧解析、find_frame、合成测试数据
│   ├── serial_worker.py      ← 后台线程串口收发、流式分帧、文本/二进制分流
│   ├── waveform_view.py      ← pyqtgraph 8 通道波形
│   ├── exporters.py          ← CSV / PNG 导出
│   └── main_window.py        ← UI 主窗口、信号编排
├── tests/                    ← pytest 单元测试（协议、流式 worker）
└── docs/superpowers/         ← 设计文档存档（来自 plan 阶段）
```

## 7. 改动时的硬性规则

1. **协议常量不要漂移**：`HEADER` / `FOOTER` / `CHANNELS` / `FRAMES` / `VREF` 改了**立刻**和固件不兼容。改前先确认固件那侧也改了。
2. **字节序永远是小端**（`<`）。
3. **采样率必须优雅降级**：拿不到 `rate=Hz` 就用 `DEFAULT_SAMPLE_RATE_HZ`。
4. **保持 PyQt 线程边界**：
   - `SerialWorker` 是 `QObject`，`moveToThread(worker_thread)` 之后**生活在 worker 线程**。
   - 主线程不要直接调它的 `_serial.read/write`——只能通过 Qt 信号槽（已声明的 `pyqtSlot`）。
   - 退出时用 `QMetaObject.invokeMethod(..., BlockingQueuedConnection)` 同步等待 `close_port` 完成再 `quit()` 线程（U2 的修复方式，别改回去）。
5. **pyqtgraph 坑**：给 `setLabel` 传 `units=` 会触发自动 SI 前缀缩放（µs→ms），导致刻度跨通道不一致。**直接把单位写进 label 文本**，例如 `setLabel("bottom", "时间 (µs)")`。

## 8. 如果你不知道该做什么

- 看 `REVIEW.md §0` 状态表里有没有"未处理"或"⚠️"的项。
- 用户可能让你**扩展功能**（多帧滚动显示、原始 CSV 保存、新触发模式、新协议字段、连续采集模式…）——基于现有结构扩展，**不要改协议常量、不要改字节序**。
- 用户可能让你**跟随固件升级**：必须先去读 `../docs/工程说明.md`（§10 列出 V1/V2 main.c 差异）与 `../firmware/User/main.c`。
- 用户可能让你**做真机端到端验证**：参考 `../docs/数据线与字节序验证方案.md`。

## 9. 关联资料的位置

本仓库内（同级目录）：
- 固件 V2（主线）：`../firmware/`（源自硬件测试代码V2）。
- 硬件文档：`../docs/工程说明.md`、`../docs/数据线与字节序验证方案.md`。
- ADS8588S 数据手册：`../docs/ads8588s.pdf`。

未随本仓库复制，仍在原硬件测试工程下：
- 原始上位机脚本：`D:\Projects\硬件测试\plot_adc.py`（本 UI 的前身，已同步 ±5V + 小端）。
- 固件 V1：`D:\Projects\硬件测试\硬件测试代码\`（旧版，仅按键触发）。

---

## 一句话总结

**这不是一个独立的串口调试器，而是一个绑死在 STM32+ADS8588S 板子上的专用 UI。**
任何看起来"奇怪"的代码（`VREF=5`、`<H` 不是 `>H`、1000 帧固定大小、`'s'` 触发字符…）背后都有硬件原因。
**改之前先问"那一边是怎么做的"**——答案在 `REVIEW.md`、`../docs/` 和 `../firmware/` 里。

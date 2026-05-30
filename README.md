# 超声波驱动 PCB 板功能测试工程 — `ultrasonic_pcb_bringup`

对一块**超声波驱动 PCB 板**做上电功能验证（bring-up）的完整工程，由两半组成：跑在板上的
**STM32 固件**，和跑在 PC 上的**上位机 UI**。

> 一次触发 = 发射超声 BPSK（`{1,-1,-1,1}`，40 kHz）→ DAMP 硬刹车消余震 →
> ADS8588S 8 通道 16 位同步采集 1000 帧 → 串口回传 → 上位机解析还原电压、画 8 通道波形。
> 用它判断板子的发射 / 采集 / 回传链路各功能是否正常。

---

## 目录结构

```
ultrasonic_pcb_bringup/
├─ firmware/   STM32F103C8 固件（Keil uVision；源自"硬件测试代码V2"主线）
├─ host/       PC 上位机（PyQt6 串口工具；源自 stm32_serial_tool，是 plot_adc.py 的 UI 版）
├─ docs/       硬件文档与数据手册
│   ├─ 工程说明.md                系统原理 / 引脚映射 / ADS8588 时序 / 协议 / 五阶段流程
│   ├─ 数据线与字节序验证方案.md     真机端到端的字节序验证步骤
│   └─ ads8588s.pdf              TI ADS8588S 数据手册
└─ README.md   本文件
```

---

## 两半如何对接（协议基线 —— 改动必须两侧同步）

| 项 | 值 |
|---|---|
| 串口 | 115200 8N1，默认 `COM3` |
| 触发 | PC 发 ASCII `'s'`（大小写均可），或按板上按键 PA11 |
| 回传帧 | `AA 55` ┃ 1000 帧 × 8 通道 × 2 字节 ┃ `55 AA`，共 **16004 字节** |
| 字节序 | 线上每个 uint16 为**小端**，按 int16 解释（`<h`/`<H`） |
| 量程 | **±5 V**：`V = int16 / 32768 × 5` |
| 采样率 | 非固定，固件实测后经串口文本 `rate=XXXXHz` 回传给上位机校准时间轴 |

> 详见 `docs/工程说明.md`（§6 数据格式）与 `host/AGENTS.md`（§3–5 协议 / 量程 / 字节序）。

---

## 快速开始

### 固件（板上）

用 Keil uVision 打开 `firmware/Project.uvprojx` → 编译 → 烧录到 STM32F103C8。
（编译产物 `Objects/`、`Listings/` 未随仓库复制，Keil 会重新生成。）

### 上位机（PC）

首次创建 conda 环境（`.conda/` 未随仓库复制，依赖清单见 `host/environment.yml`）。本机 conda 对
Anaconda `defaults` 频道有 ToS 拦截，故用 `--override-channels -c conda-forge` 只走 conda-forge：

```powershell
& "D:\Tools\miniconda3\Scripts\conda.exe" create --prefix "D:\Projects\ultrasonic_pcb_bringup\host\.conda" --override-channels -c conda-forge --yes python=3.12 pyqt6 pyqtgraph pyserial numpy pytest
```

运行与测试：

```powershell
cd D:\Projects\ultrasonic_pcb_bringup\host
& ".\.conda\python.exe" ".\main.py"      # 启动上位机
& ".\.conda\python.exe" -m pytest -q      # 跑单元测试（期望 14 passed）
```

更多细节见 `host/README.md`、`host/AGENTS.md`（agent 入口）、`host/REVIEW.md`（bug 修复记录）。

---

## 关于本次整理

- **来源**：`D:\Projects\硬件测试\硬件测试代码V2`（固件）+ `D:\Projects\stm32_serial_tool`（上位机）
  + `D:\Projects\硬件测试` 的文档与数据手册。**原工程均未改动**，本目录是复制整理后的副本。
- **只复制源码**：跳过了 conda 环境 `.conda/`、Python 缓存（`__pycache__`/`.pytest_cache`/`.codegraph`）、
  Keil 编译产物 `Objects/`、`Listings/`、per-user Keil 窗口布局 `*.uvguix.*`，以及上位机旧的 `.git` 历史。
- **未收入**：固件 V1（`硬件测试代码`）与原始 `plot_adc.py`（上位机前身脚本），它们仍在原
  `D:\Projects\硬件测试` 目录下。
- **版本管理**：尚未 `git init`；已附 `.gitignore`，需要时在本目录执行 `git init` 即可作为统一仓库管理。

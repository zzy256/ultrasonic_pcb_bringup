# 测试与代码审查报告

> 审查对象：`stm32_serial_tool`（由 `plot_adc.py` 演进的 PyQt6 UI 版本）及其与 STM32 固件工程（`硬件测试`）的协议一致性。
> 背景：UI 由 Codex 完成，但 Codex **只看到 `plot_adc.py`，不了解 STM32 固件与硬件**。本文对照真实固件协议 + ADS8588S 数据手册复核。
> 日期：2026-05-27
> **结论**：UI 架构与工程化质量高；但发现 **2 个影响数据正确性的问题**——① 量程错误（**已确认**），② 字节序/端序（**待真机验证**）。另有若干中/低优代码与文档问题。

---

## 0. 问题总览

| 编号 | 问题 | 状态 | 严重度 | 影响 | 位置 |
|---|---|---|---|---|---|
| **D1** | **量程错误**：板子是 ±5V，代码按 ±10V（`VREF=10`）解析 | ✅ **已确认并修复** | 🔴 高 | 所有电压**偏大一倍** | `plot_adc.py`、`app/config.py`（+测试、README） |
| **D2** | **字节序**：固件小端发送，上位机按大端解析 | ✅ **已确认并修复** | 🔴 高 | 数值被**字节交换** | `plot_adc.py:22,45`、`app/adc_protocol.py:22,68,104,105`、`tests/test_adc_protocol.py:87` |
| U1 | 测试用大端合成数据自洽，**测不出 D2** | — | 🟡 中 | 假阳性 | `tests/` |
| U2 | 关窗口时串口可能未优雅关闭（线程竞态） | ✅ **已修复** | 🟡 中 | 端口偶发占用 | `app/main_window.py:62` |
| U3 | 连接状态靠按钮文字 / 两套分帧逻辑 / "帧"术语歧义 | ✅ **已修复** | 🟢 低 | 可维护性 | `main_window.py`、`serial_worker.py`、`adc_protocol.py`、`README.md` |
| F1 | 固件 TIM2 首次 CONVST 约 65ms 后才点火 | — | 🟢 低 | 起步延迟 | `ads8588.c`（固件） |
| F2 | 固件注释称"TIM2 是 32 位"（实为 16 位） | — | 🟢 低 | — | `ads8588.c`（固件） |
| F3 | 固件源码中文注释乱码（GBK/UTF-8 混用） | — | 🟢 低 | 可读性 | 固件多文件 |
| F4 | 文档与代码不一致（码元 100µs vs 500µs；双片 FPGA vs 单片） | — | 🟢 低 | — | `测试方案.md`（固件） |

> D1 与 D2 **独立、但叠加在同一条换算链上**：D1 是缩放系数错（×2），D2 是字节顺序错。两者要分别修。

---

## 1. 已完成的验证记录

| 验证项 | 方式 | 结果 |
|---|---|---|
| 单元测试 | `& ".\.conda\python.exe" -m pytest -q` | ✅ 14 passed |
| UI 冒烟（离屏） | `QT_QPA_PLATFORM=offscreen` 构建主窗口 + `on_frame_received` + 导出 | ✅ 通过（CSV 103KB / PNG 55KB） |
| 字节序一致性（D2） | 真实码值模拟固件小端发送，比对解析值 | ❌ **不一致（见 §2.2）** |
| 量程（D1） | 查 ADS8588S 数据手册 §8.4.1.2 + 用户实测板子 | ✅ **确认为 ±5V** |

> 离屏冒烟的 `QFontDatabase: Cannot find font directory` 仅无头环境提示，真机 GUI 无影响，非缺陷。

---

## 2. 数据正确性问题（关键）

### 2.1 🔴【已确认】量程错误：±5V 板子按 ±10V 解析

**事实**：经查 ADS8588S 数据手册并由用户实测确认，板子的 `RANGE` 引脚为低电平 → **±5V 量程**。
数据手册 §8.4.1.2：RANGE 逻辑高 = ±10V，逻辑低 = ±5V（前提 STBY=高）；基准固定 2.5V。

**代码现状**：`code/32768 × VREF`，`VREF=10`（即按 ±10V）。

**后果**：缩放系数大一倍 → **所有显示电压偏大一倍**（真实 +2V 显示成 +4V）。

**应改**：`VREF 10 → 5`，涉及多处（见 §6 D1）。**与固件无关**（固件只搬运原始码值）。

> ✅ **已于 2026-05-27 修复**：`plot_adc.py`、`app/config.py` 的 `VREF=5`，同步更新 `tests/` 断言与 README，14 项测试通过。

### 2.2 🔴【已确认，待修复】字节序与固件不一致

**固件事实**：`ADS8588_SendBuffer()` 用 `Serial_SendArray((uint8_t*)&ADS_Buffer[i], 16)` 把
`ADS_Frame { uint16_t ch[8]; }` 直接内存转储。STM32（Cortex-M3）是**小端**，故每通道**低字节在前**。

**上位机却按大端解析**：
- `app/adc_protocol.py:22` → `struct.unpack(">h", struct.pack(">H", raw))`
- `app/adc_protocol.py:68` → `np.frombuffer(frame_bytes, dtype=">u2")`

**实测**（真实码值 `0x1234`）：

```
STM32 uint16 code   : 0x1234 (4660)
wire bytes(小端转储) : 34 12
上位机 >h 解出(大端) : 13330 -> (按±10V)4.068 V   ← 当前显示
正确  <h 应得(小端) : 4660  -> (按±10V)1.422 V   ← 真实
```

即数值被**字节交换**，波形幅度与形状都失真。

> ⚠️ 此大端写法**与原始 `plot_adc.py` 完全一致，Codex 只是忠实搬运，未改坏**。

**✅ 真机验证结果**：按 `硬件测试\数据线与字节序验证方案.md` 的数字置位法实测（DB14 → 3.3V、其余 → GND，图案 `P = 0x4000`）：

| 项 | 值 |
|---|---|
| 期望（端序正确）显示 | ≈ **+2500 mV** |
| **实际显示** | ≈ **+9.77 mV** |

`9.77 mV` 正好等于 `64 / 32768 × 5`，即大端把小端字节 `00 40` 误读成 `0x0040 = 64`。
**反推：STM32 实际读到的就是 `0x4000`**（与跳线图案一致 → 数据线接线正确），所以 9.77 mV 完全由 Python 大端解析造成；"硬件高/低字节接反 + 软件大端两次交换相互抵消"的备选解释被排除。

**结论**：纯软件 bug，按 §6 D2 改 `>` → `<` 即可。

> ✅ **已于 2026-05-30 修复**：按 §6 D2 清单一次性改完 8 处（含测试名"大端"→"小端"），14 项测试通过。下一步：用同一 DB14 跳线图案复测，Python 应显示 ≈ **+2500 mV**（不再是 +9.77 mV）。

---

## 3. UI 版代码审查发现

### 3.1 🟡 测试假阳性，掩盖 D2

`build_synthetic_frame()`（`app/adc_protocol.py:104`）用 `">i2"` 生成**大端**数据，`parse_frame` 又用大端读——
**测试是自洽闭环**，14 项全过，但**无法验证与真实固件的一致性**。`tests/test_adc_protocol.py:31,87` 的
`0x4000→+5V` 等断言只在验证"大端内部约定"，而非"与 STM32 一致"。**测试通过 ≠ 能正确解析真机数据。**

### 3.2 🟡 关闭窗口时串口可能未优雅关闭

`app/main_window.py:62-66`：

```python
self.close_requested.emit()    # 队列信号 → 排到 worker 线程
self._worker_thread.quit()      # 立即请求事件循环退出
self._worker_thread.wait(1500)
```

`close_requested` 为跨线程队列连接，紧接 `quit()` 不保证 `close_port` 槽在事件循环退出前执行，退出时串口可能未
`close()`。Windows 下 OS 会回收端口，影响有限，但紧接着重开可能偶发"端口被占用"。

> ✅ **已修复**：改用 `QMetaObject.invokeMethod(..., BlockingQueuedConnection)` 在主线程同步等待 worker 完成 `close_port` 后再 `quit()` 线程。

### 3.3 🟢 低优项

- **连接状态靠按钮文字判断**（`app/main_window.py:183` `if self.connect_button.text()=="断开"`）：脆弱，UI 文案一改即坏，建议用布尔状态量。
- **两套分帧逻辑并存**：`adc_protocol.find_frame`（单帧，测试用）与 `serial_worker._consume_stream`（流式，UI 实际用）行为相似但独立维护，有发散风险。
- **"帧"术语歧义**：本工程"一帧"= 整包 1000 采样点；固件内部"采集帧"是 8 通道一次快照（16 字节）。逻辑无误，建议在 README 注明。

> ✅ **三项已全部修复**：
> - U3a：`MainWindow` 改用 `self._connected: bool` 维护连接状态，`toggle_connection` 与 `_set_connected` 都改读这个量。
> - U3b：`adc_protocol.py` 暴露 `PACKET_SIZE` 常量；`serial_worker._consume_stream` 改为剥离文本后直接调用 `find_frame()` 做帧校验，并删除冗余的 `_discard_corrupt_candidate`。两条分帧逻辑现共用同一实现。
> - U3c：`README.md` 增加"关于'帧'的术语"小节，区分**传输帧**（1000 采样点 × 8 通道，16000 字节）与固件内部**采集帧**（8 通道一次快照，16 字节）。

---

## 4. 相关固件 / 文档侧问题（非本工程范围，供参考）

来自对 `硬件测试` 固件工程的通读，列此以便整体闭环：

- **F1 TIM2 首触发延迟**：`ads8588.c` 中 `TIM2->ARR=0xFFFF`、1µs/tick → 首次 CONVST 约 **65ms** 后才点火（之后才全速链式采集）。功能正常，仅起步延迟。
- **F2 注释笔误**：同处注释称"TIM2 是 32 位计数器"，但 F103 的 TIM2 实为 **16 位**。
- **F3 注释乱码**：部分 `.c` 文件中文注释为 GBK/UTF-8 混用乱码（如 `������`），不影响编译。
- **F4 文档与代码不一致**：`测试方案.md` 早段假设码元 `Tb=100µs`，实际固件用 **500µs**；文档描述双片 ADS8588S + FPGA 16 通道架构，固件实为单片 8 通道简化版。

---

## 5. 验证步骤

### 5.1 回归（任何改动后）

```powershell
cd D:\Projects\stm32_serial_tool
& ".\.conda\python.exe" -m pytest -q
```

UI 冒烟（无需真机）：

```powershell
$env:QT_QPA_PLATFORM='offscreen'
& ".\.conda\python.exe" -c "import os,tempfile; from PyQt6.QtWidgets import QApplication; from app.main_window import MainWindow; from app.adc_protocol import build_synthetic_frame, parse_frame, find_frame; from app.exporters import save_frame_csv; app=QApplication([]); w=MainWindow(); p,_=find_frame(bytearray(build_synthetic_frame())); f=parse_frame(p); w.on_frame_received(f,200000); save_frame_csv(os.path.join(tempfile.gettempdir(),'smoke.csv'),f,200000); w._worker_thread.quit(); w._worker_thread.wait(1000); print('SMOKE OK')"
```

### 5.2 D1 量程（已确认，无需再验）

数据手册 §8.4.1.2 + 实测 RANGE 脚为低 → ±5V。直接按 §6 改 `VREF=5`，改后用任意已知输入复核显示值。

### 5.3 D2 字节序真机验证（必须做）

因板子无法干净注入已知模拟电压，采用**数字置位法**（详见
`硬件测试\数据线与字节序验证方案.md`）：把 DB14 接 3.3V（图案 `0x4000`），在 STM32 侧打印原始码值 `[BUS]`：

- STM32 打印 `0x4000` 且 Python 显示 ≈ **+2500 mV**（= 16384/32768 × 5）→ 端序正确；
- STM32 打印 `0x4000` 但 Python 显示 ≈ **+10 mV**（≈ 0，大端把 `0x4000` 读成 `0x0040`=64 → 64/32768×5）→ **端序错** → 按 §6 D2 改；
- STM32 打印非 `0x4000` → 数据线接线错，先查接线。

> ⚠️ 测试时务必避免总线冲突：断开数据线与 ADC，或保证 `CS` 高且不触发转换；未接的 DB 线需下拉为 0。

---

## 6. 修复建议（确认后再改）

### D1 量程：`VREF 10 → 5`

| 文件 | 位置 | 现状 | 改为 |
|---|---|---|---|
| `硬件测试\plot_adc.py` | `VREF = 10.0` | 10.0 | **5.0** |
| `app/config.py` | `DEFAULT_VREF = 10.0` | 10.0 | **5.0** |
| `tests/test_adc_protocol.py` | `code_to_voltage` 断言 | `0x4000→5.0 / 0x8000→-10.0 / 0xC000→-5.0` | **`2.5 / -5.0 / -2.5`** |
| `README.md` | "电压范围：+-10V" | ±10V | **±5V** |

> ⚠️ 不改测试断言会导致 pytest 失败（`0x4000` 在 ±5V 下应为 2.5V）。

### D2 字节序（已确认，可直接修复）：`>` → `<`

**改动清单**（共 7 处，全部把大端 `>` 改成小端 `<`）：

| # | 文件:行 | 现状（片段） | 改为 |
|---|---|---|---|
| 1 | `D:\Projects\硬件测试\plot_adc.py:22` | `struct.unpack('>h', struct.pack('>H', raw_uint16))` | `'<h'` / `'<H'` |
| 2 | `D:\Projects\硬件测试\plot_adc.py:45` | `struct.unpack_from('>H', frame_bytes, offset + ch * 2)` | `'<H'` |
| 3 | `D:\Projects\stm32_serial_tool\app\adc_protocol.py:22` | `struct.unpack(">h", struct.pack(">H", raw_uint16))` | `"<h"` / `"<H"` |
| 4 | `D:\Projects\stm32_serial_tool\app\adc_protocol.py:68` | `np.frombuffer(frame_bytes, dtype=">u2")` | `dtype="<u2"` |
| 5 | `D:\Projects\stm32_serial_tool\app\adc_protocol.py:104` | `(clipped * 32768.0).astype(">i2")` | `.astype("<i2")` |
| 6 | `D:\Projects\stm32_serial_tool\app\adc_protocol.py:105` | `signed.astype(">i2").tobytes()` | `.astype("<i2")` |
| 7 | `D:\Projects\stm32_serial_tool\tests\test_adc_protocol.py:87` | `values.append(struct.pack(">H", raw))` | `pack("<H", raw)` |

**注意事项**：
- `code_to_voltage` 那两处（#1、#3）"打包+解包同一端序"，本身**端序不变量**——只改不变性。建议照改保持代码语义一致。
- **第 7 处必须改**：测试里手工构造的是合成字节流喂给 `parse_frame`，若只改 `parse_frame` 而不改测试数据，`test_parse_frame_returns_volts_array` 会失败。
- 测试函数名 `test_代码值按有符号大端电压解释` 里的 "大端" 已不准确，可顺手改为 `test_代码值按有符号小端电压解释`（非必需）。

**修复后验证**：

```powershell
cd D:\Projects\stm32_serial_tool
& ".\.conda\python.exe" -m pytest -q
```

期望 `14 passed`。然后用 DB14 → 3.3V 的同一跳线图案复测，Python 应显示 **≈ +2500 mV**（而非 +9.77 mV）。

### 其余

U2 关串口竞态、U3 按钮状态量 / 分帧逻辑合并、F1–F4 固件与文档问题，按需处理。

---

## 7. 值得保留的优点

- **线程模型正确**：`QTimer(self)` 先建后 `moveToThread`，定时器随父对象迁移，`open_port` 经队列信号在 worker 线程内 `start()`——PyQt 最易踩错处写对了。
- **流式分帧健壮**：文本/二进制分流、坏帧跳过、跨包半帧头保留均处理且有测试。
- **采样率优雅降级**：解析不到 `rate=Hz` 时回退 200kHz，恰好匹配 V1 固件固定 200kHz；V2 用实测值。
- **协议常量集中**于 `config.py`，并有"常量固定"测试防漂移。

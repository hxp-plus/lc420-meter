# LC420 Meter — 华硕 ProArt LC 420 灯条显示 CPU 温度（Windows）

让 **华硕 ProArt LC 420 水冷**的前置 5 格 LED 灯条实时显示 **CPU 温度**——
完全绕开 Armoury Crate，也就绕开了它在微星主板上"读不到 CPU 温度"的限制。

> English: see [README.md](README.md)

## 它解决什么问题

Armoury Crate 在微星主板上拿不到 CPU 温度（它依赖 AURA 硬件传感器链路，微星板
不提供），于是灯条只能显示 CPU/内存占用率等软件数值。本项目直接换一条路：

- **温度源**：本机已安装的 **AMD Ryzen Master SDK** 内核驱动
  （`AMDRyzenMasterDriverV29`，随 AMD 芯片组驱动 / MSI Center / Ryzen Master 装好）。
  从 CPU 内部直接读 **Tctl**——与 Ryzen Master、HWiNFO、Linux k10temp 同一数值。
- **灯条控制**：原生 **USB HID**（`0B05:1AFE` 接口 2，65 字节输出报告）。协议来自
  Linux 逆向项目 [cagriekin/proart-meter](https://github.com/cagriekin/proart-meter)，
  已在 Windows 上用 `hidapi` 验证**逐字节完全一致**，无需替换任何 USB 驱动。

## 特性

- 一个文件夹搞定：免安装、免服务、双击即用
- 常驻系统托盘，关窗口不退出（右键托盘：暂停 / 重载配置 / 退出）
- 每格独立 RGB，默认绿→黄绿→黄→橙→红温度渐进色
- `config.json` **热重载**：改完保存，几秒内生效
- 每 12 秒重申显示状态——从 Armoury Crate 手里抢回灯条
- USB 拔插、温度源故障均自动恢复

## 环境要求

| | |
|---|---|
| 系统 | Windows 10 / 11 x64 |
| 硬件 | ProArt LC 420，USB 线接主板 9 针 USB 口 |
| CPU | AMD Ryzen（已装 Ryzen Master SDK——AMD 芯片组驱动或 MSI Center 自带） |
| Python | 3.9+ · `pip install hidapi pystray pillow` |
| 管理员 | **需要**。RMSDK 驱动只响应提权客户端；程序启动时自动弹一次 UAC |

Intel CPU 暂不支持（温度源是 AMD 专用路径；HID 侧通用）。

## 快速开始

```bash
git clone https://github.com/<你>/lc420-meter.git
cd lc420-meter
pip install hidapi pystray pillow
# 双击 LC420-Meter.bat → UAC 点"是"
```

灯条立即跟随 CPU 温度。首次运行会自动生成默认 `config.json`。

### 可选（推荐）：毫秒级温度刷新

不编译时程序退回官方 `AMDRyzenMasterCLI.exe`（每 10~20 秒采一次，后台线程刷新）。
编译一个约 5KB 的 C++ 封装后可 2 秒刷新（走 `GetPMTableData`）：

```powershell
winget install Microsoft.VisualStudio.2022.BuildTools   # 若未安装
powershell -ExecutionPolicy Bypass -File build.ps1
```

`build.ps1` 会针对 `C:\Program Files\AMD\RyzenMasterSDK` 编译 `bin\lc420_temp.dll`
并把所需 AMD DLL 拷到旁边。**AMD 的二进制不允许再分发——仓库刻意不含它们，
build.ps1 在你本机一键补齐。**

## 配置 `config.json`（全部字段热重载）

| 字段 | 默认值 | 说明 |
|---|---|---|
| `poll_seconds` | `2` | 轮询温度间隔（秒） |
| `min_refresh_seconds` | `12` | 格数不变时也定期重申灯条 |
| `thresholds` | `[40,50,60,70,80]` | °C 递增；点亮格数 = 超过的档数 |
| `colors` | `["2ECC40","7FFF00","FFDC00","FF851B","FF4136"]` | 5 格十六进制 RGB，从下到上 |
| `calibration_offset` | `0` | 温度偏移（°C） |
| `test_mode` | `false` | `true`=正弦假温度驱动灯条（免管理员，验硬件用） |

### 开机自启（推荐，免 UAC 弹窗）

一键脚本（自动请求一次提权）：

```
powershell -ExecutionPolicy Bypass -File autostart-install.ps1      # 安装
powershell -ExecutionPolicy Bypass -File autostart-uninstall.ps1    # 卸载
```

原理：注册计划任务「LC420 Meter」＝登录时触发 + 延时 30 秒 + 最高权限运行，
之后每次开机自动上工，全程无弹框。

手动等价做法：任务计划程序 → 创建任务：触发器"登录时"；操作"启动程序"→
`<仓库目录>\LC420-Meter.bat`；勾选 **「使用最高权限运行」**。

### 与 Armoury Crate 冲突？

**不用卸载/关闭 AC**。在 AC「设备」→ LC 420（AURA LED Controller）里把该设备的
灯条/显示联动关掉即可。就算不动 AC，本程序每 12 秒也会夺回显示。

## HID 协议速查

`0B05:1AFE` 接口 2，65 字节输出报告，首字节 = 报告 ID `0xEC`；应答在中断端点 `0x82`。

| 命令 | 帧 | 备注 |
|---|---|---|
| 直接写 | `40 80 00 <level 0-5> [R G B]×5` | 格数 + 每格颜色 |
| 复位 | `B8` | 换级前必发；随后读掉 EP `0x82` 应答 |
| 设模式 | `35 00 00 00 FF` | 手动模式 |
| **初始化** | 4×`40 80 00 02 …` → `B8` → 读 → `35 …` | 抓包回放 |
| **换级** | `B8` → 读 → `35 …` → 5×(`40 …`，间隔 20ms) | 必须重复 5 次才可靠 |

## 致谢

- [cagriekin/proart-meter](https://github.com/cagriekin/proart-meter) — 原始 Linux
  守护进程，本项目全部 USB 协议知识源自其逆向成果（MIT）。
- AMD — Ryzen Master SDK（经由目标机器上已安装的内核驱动调用）。

## 许可证

MIT — 见 [LICENSE](LICENSE)。

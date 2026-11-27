# LC420 Meter — CPU temperature on the ASUS ProArt LC 420 LED bar (Windows)

Turns the front 5-bar LED meter of the **ASUS ProArt LC 420 AIO cooler** into a live
**CPU temperature** gauge on Windows — bypassing Armoury Crate entirely, and with it the
"MSI motherboard → CPU temperature unavailable" limitation.

> 简体中文：[README.zh-CN.md](README.zh-CN.md)

## What problem this solves

On MSI motherboards, Armoury Crate cannot read the CPU temperature (it expects an AURA
hardware sensor link the MSI board doesn't expose), so the LC 420 meter can only show
things like CPU/RAM load. This project sidesteps Armoury Crate completely:

- **Temperature source**: the **AMD Ryzen Master SDK** kernel driver
  (`AMDRyzenMasterDriverV29`, already installed by AMD chipset drivers / MSI Center /
  Ryzen Master). It reads **Tctl straight from the CPU** — the same value as Ryzen
  Master, HWiNFO, or Linux `k10temp`.
- **LED display**: plain **USB HID** (`0B05:1AFE`, interface 2, 65-byte output reports).
  The protocol comes from the reverse-engineered Linux project
  [cagriekin/proart-meter](https://github.com/cagriekin/proart-meter) and was verified
  **byte-for-byte identical on Windows** with `hidapi` — no custom USB driver needed.

## Features

- Single folder: no installer, no services — double-click and forget
- Tray-resident; closing windows never kills it (right-click tray: pause / reload / quit)
- Per-bar RGB colors (green→yellow→orange→red thermal gradient by default)
- `config.json` **hot-reload**: edit and save, takes effect in seconds
- Re-asserts its display every 12 s — wins the meter back from Armoury Crate
- Survives USB unplug/replug and temperature-source failures

## Requirements

| | |
|---|---|
| OS | Windows 10 / 11 x64 |
| Cooler | ASUS ProArt LC 420, USB cable attached to a board header |
| CPU | AMD Ryzen (Ryzen Master SDK installed — ships with AMD chipset drivers or MSI Center) |
| Python | 3.9+ · `pip install hidapi pystray pillow` |
| Admin | **Yes** — the RMSDK driver only answers elevated clients. The app auto-requests UAC on start. |

Intel CPUs not supported yet (the temperature path is AMD-specific; the HID side is generic).

## Quick start

```bash
git clone https://github.com/<you>/lc420-meter.git
cd lc420-meter
pip install hidapi pystray pillow
# double-click LC420-Meter.bat → allow the UAC prompt
```

The LED bar follows your CPU temperature immediately. A first-run `config.json` is
created automatically.

### Optional (recommended): fast temperature reads

Without building anything, the app falls back to the official `AMDRyzenMasterCLI.exe`
(~10–20 s per reading, refreshed in a background thread). Building a ~5 KB C++ wrapper
gives 2-second updates via `GetPMTableData()`:

```powershell
winget install Microsoft.VisualStudio.2022.BuildTools   # if not installed
powershell -ExecutionPolicy Bypass -File build.ps1
```

`build.ps1` compiles `bin\lc420_temp.dll` against the AMD SDK at
`C:\Program Files\AMD\RyzenMasterSDK` and copies the required AMD DLLs beside it.
**Those AMD binaries are not redistributable — this repo deliberately excludes them;
`build.ps1` recreates everything locally.**

## Configuration — `config.json`

| Key | Default | Meaning |
|---|---|---|
| `poll_seconds` | `2` | temperature poll interval |
| `min_refresh_seconds` | `12` | re-assert LED state even when level is unchanged |
| `thresholds` | `[40,50,60,70,80]` | °C, ascending; bars lit = thresholds passed |
| `colors` | `["2ECC40","7FFF00","FFDC00","FF851B","FF4136"]` | per-bar hex RGB, bottom→top |
| `calibration_offset` | `0` | °C added to every reading |
| `test_mode` | `false` | sine-wave fake temperature — verifies hardware without admin |

All edits hot-reload automatically (file mtime is polled).

### Start on boot without UAC prompts

One-shot script (auto-elevates once):

```powershell
powershell -ExecutionPolicy Bypass -File autostart-install.ps1      # install
powershell -ExecutionPolicy Bypass -File autostart-uninstall.ps1    # remove
```

It registers a scheduled task ("LC420 Meter"): *At log on* + 30 s delay +
*Run with highest privileges* — silent on every boot afterwards.

Equivalent manual setup: Task Scheduler → Create Task: trigger *At log on*,
action *Start a program* → `<repo folder>\LC420-Meter.bat`,
✔ *Run with highest privileges*.

### Conflicts with Armoury Crate

You do **not** need to uninstall Armoury Crate. In AC → Devices → the LC 420 /
AURA device, turn off its meter/display link and this app owns the bar. Even if you
leave AC alone, the 12 s re-assert recovers the display.

## HID protocol cheat-sheet

65-byte HID output reports on `0B05:1AFE` interface 2, byte 0 = report ID `0xEC`.
Device answers on interrupt EP `0x82`.

| Command | Frame | Notes |
|---|---|---|
| direct write | `40 80 00 <level 0–5> [R G B]×5` | bar count + per-bar colors |
| reset | `B8` | required before a level change; then drain EP `0x82` |
| mode set | `35 00 00 00 FF` | manual mode |
| **init** | 4×`40 80 00 02 …` → `B8` → read → `35 …` | replayed from Windows capture |
| **level update** | `B8` → read → `35 …` → 5×(`40 …`, 20 ms apart) | the ×5 repeat is required for reliability |

## Credits

- [cagriekin/proart-meter](https://github.com/cagriekin/proart-meter) — original Linux
  daemon; all USB protocol knowledge here derives from its reverse-engineering work (MIT).
- AMD — Ryzen Master SDK (used through the driver already present on target machines).

## License

MIT — see [LICENSE](LICENSE).

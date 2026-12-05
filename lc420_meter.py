#!/usr/bin/env pythonw
# -*- coding: utf-8 -*-
"""LC420 Meter — 华硕 ProArt LC 420 灯条显示 CPU 温度（不依赖 Armoury Crate/微星联动）。

原理：
  温度源 = 本机已安装的 AMD Ryzen Master SDK（内核驱动 AMDRyzenMasterDriverV29 已在运行，
           需一次性 UAC 提权；本程序会自动以管理员身份重启自己）。
  显示端 = 直接走 USB HID 向水冷接口 2 写 65 字节报告（协议移植自 cagriekin/proart-meter）。

用法：
  双击运行 / python lc420_meter.py 。窗口关闭不等于退出：程序常驻托盘，
  右键托盘图标 暂停/继续、重载配置、退出。改 config.json 后点“重载配置”即时生效。
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
WRAPPER = os.path.join(APP_DIR, "bin", "lc420_temp.dll")
LOG_PATH = os.path.join(APP_DIR, "log.txt")

VID, PID = 0x0B05, 0x1AFE
REPORT_ID, REPORT_LEN = 0xEC, 65
SDK_BIN = r"C:\Program Files\AMD\RyzenMasterSDK\bin"
RMSDK_CLI = r"C:\Program Files\AMD\RyzenMasterSDK\AMDRyzenMasterCLI\bin-prebuilt\AMDRyzenMasterCLI.exe"

DEFAULTS = {
    # 轮询 CPU 温度的间隔（秒）
    "poll_seconds": 2,
    # 灯条最少每 N 秒重申一次（防止别的软件抢占后画面停留在旧值）
    "min_refresh_seconds": 30,
    # 5 档阈值（°C）：达到第 i 档点亮 i+1 格。例：45°C→2 格，85°C→5 格
    "thresholds": [40, 50, 60, 70, 80],
    # 从下到上 5 格的颜色（十六进制 RGB）
    "colors": ["2ECC40", "7FFF00", "FFDC00", "FF851B", "FF4136"],
    # 温度偏移（°C）：如想让灯条更保守可填 +5
    "calibration_offset": 0,
    # 调试用：正弦假温度，无需管理员即可看灯条流动
    "test_mode": False,
}

log_lock = threading.Lock()


def log(msg):
    line = "%s %s" % (time.strftime("%H:%M:%S"), msg)
    with log_lock:
        try:
            if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 200000:
                os.replace(LOG_PATH, LOG_PATH + ".1")
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d ") + line + "\n")
        except OSError:
            pass
    try:
        if sys.stdout is not None:
            print(line, flush=True)
    except Exception:
        pass


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            user = json.load(f)
        if isinstance(user, dict):
            for k, v in user.items():
                if k in cfg:
                    cfg[k] = v
    except FileNotFoundError:
        example = os.path.join(APP_DIR, "config.example.json")
        seed = DEFAULTS
        try:
            with open(example, encoding="utf-8") as f:
                seed = json.load(f)
        except OSError:
            pass
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(seed, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("config.json 解析失败，用默认值: %s" % e)
    # 校验
    try:
        th = [float(x) for x in cfg["thresholds"]]
        assert len(th) == 5 and all(th[i] < th[i + 1] for i in range(4))
        cfg["thresholds"] = th
    except Exception:
        log("thresholds 非法，重置为默认")
        cfg["thresholds"] = list(DEFAULTS["thresholds"])
    cols = []
    for c in list(cfg["colors"])[:5]:
        s = str(c).lstrip("#")
        cols.append(int(s, 16) if len(s) == 6 else 0x2ECC40)
    while len(cols) < 5:
        cols.append(cols[-1] if cols else 0x2ECC40)
    cfg["colors"] = cols
    return cfg


# ---------------------------------------------------------------- 温度源
class TempSource:
    """AMD RMSDK：优先用自编译封装 dll，失败则退回官方 CLI（均需管理员）。

    CLI 路线很慢（GetAllInfo 一次十几秒），因此放在后台线程里刷新，
    read() 永远返回最近一次成功的缓存值。"""

    def __init__(self):
        self.dll = None
        self.cli_ok = False
        self._cached = None
        self._stop = threading.Event()
        if os.path.exists(WRAPPER):
            try:
                os.add_dll_directory(SDK_BIN)
            except OSError:
                pass
            try:
                self.dll = ctypes.WinDLL(WRAPPER)
                self.dll.lc420_temp_open.restype = ctypes.c_int
                self.dll.lc420_temp_get.restype = ctypes.c_int
                self.dll.lc420_temp_get.argtypes = [ctypes.POINTER(ctypes.c_double)]
            except Exception as e:
                log("加载 lc420_temp.dll 失败: %s" % e)
                self.dll = None
        if self.dll is not None:
            # open() 幂等；驱动开机时可能晚就绪，read() 里会持续重试
            rc = self.dll.lc420_temp_open()
            if rc != 0:
                log("温度驱动暂未就绪 (rc=%d)，后台持续重试" % rc)
        else:
            log("缺少 %s —— 将使用 CLI 温度源；建议运行 build.ps1 编译以获得秒级刷新" % WRAPPER)
            self.cli_ok = os.path.exists(RMSDK_CLI)
            if self.cli_ok:
                threading.Thread(target=self._cli_loop, daemon=True).start()

    def close(self):
        self._stop.set()

    def read(self):
        if self.dll is not None:
            v = ctypes.c_double(0)
            rc = self.dll.lc420_temp_get(ctypes.byref(v))
            if rc == 0 and 1.0 < v.value < 250.0:
                return v.value
            return None
        return self._cached

    def _cli_loop(self):
        while not self._stop.is_set():
            val = self._read_cli()
            if val is not None:
                self._cached = val
            self._stop.wait(5.0)

    @staticmethod
    def _read_cli():
        # GetAllInfo 是唯一在 Zen5 CLI 上仍可读出温度的命令
        # （GetCurrentTemperature/GetPowerMonitorDetails 单独调用已废弃，需解析 PMTableData 行）
        try:
            p = subprocess.run(
                [RMSDK_CLI, "--api", "GetAllInfo"],
                capture_output=True, text=True, timeout=60,
                cwd=os.path.dirname(RMSDK_CLI),
                creationflags=0x08000000)  # CREATE_NO_WINDOW
            for line in (p.stdout or "").splitlines():
                if "GetCurrentTemperature" in line and "Celsius" in line:
                    seg = line.split("...")[-1]
                    try:
                        return float(seg.replace("Celsius", "").strip())
                    except ValueError:
                        pass
            # 兜底：cHTC Current Value 就是 Tctl
            for line in (p.stdout or "").splitlines():
                if "cHTC Current Value" in line:
                    try:
                        return float(line.split(":")[-1].split()[0])
                    except (ValueError, IndexError):
                        pass
        except Exception as e:
            log("CLI 温度读取失败: %s" % e)
        return None


class TestSource:
    def __init__(self):
        self.t0 = time.time()

    def read(self):
        import math
        return 30.0 + 30.0 * (0.5 + 0.5 * math.sin((time.time() - self.t0) * 0.35))


# ---------------------------------------------------------------- 灯条设备
class Meter:
    def __init__(self):
        import hid
        self.hid = hid
        self.dev = None

    def open(self):
        for d in self.hid.enumerate(VID, PID):
            if d.get("interface_number") == 2:
                self.dev = self.hid.device()
                self.dev.open_path(d["path"])
                return True
        return False

    def _write(self, payload):
        buf = bytes([REPORT_ID]) + payload + b"\x00" * (REPORT_LEN - 1 - len(payload))
        self.dev.write(buf)

    def _read(self):
        try:
            return self.dev.read(REPORT_LEN, 500)
        except Exception:
            try:
                return self.dev.read(REPORT_LEN)
            except Exception:
                return None

    def init_seq(self):
        colors = self._rgb(CURRENT_COLORS)
        for _ in range(4):
            self._write(bytes([0x40, 0x80, 0x00, 0x02]) + colors)
        self._write(bytes([0xB8]))
        self._read()
        self._write(bytes([0x35, 0x00, 0x00, 0x00, 0xFF]))

    @staticmethod
    def _rgb(colors):
        return bytes(b for c in colors for b in ((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF))

    def set_level(self, level):
        level = max(0, min(5, int(level)))
        self._write(bytes([0xB8]))
        self._read()
        self._write(bytes([0x35, 0x00, 0x00, 0x00, 0xFF]))
        payload = bytes([0x40, 0x80, 0x00, level]) + self._rgb(CURRENT_COLORS)
        for _ in range(5):
            self._write(payload)
            time.sleep(0.02)

    def close(self):
        try:
            if self.dev:
                self.dev.close()
        except Exception:
            pass
        self.dev = None


CURRENT_COLORS = []


# ---------------------------------------------------------------- 托盘
_font_cache = {}


def _icon_font(px):
    from PIL import ImageFont
    f = _font_cache.get(px)
    if f is None:
        for name in ("arialbd.ttf", "segoeuib.ttf", "arial.ttf"):
            try:
                f = ImageFont.truetype(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                                    "Fonts", name), px)
                break
            except OSError:
                continue
        if f is None:
            f = ImageFont.load_default()
        _font_cache[px] = f
    return f


def make_icon_img(level, temp):
    """64x64 图标：圆角深色底 + 居中温度数字（颜色 = 当前点亮的最高格颜色）。"""
    from PIL import Image, ImageDraw
    W, H = 64, 64
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, W - 2, H - 2], 12, fill=(24, 24, 29, 235),
                        outline=(105, 105, 115, 255), width=2)
    txt = "--" if temp is None else str(int(round(temp)))
    if 1 <= level <= len(CURRENT_COLORS):
        c = CURRENT_COLORS[level - 1]
        col = ((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF, 255)
    else:
        col = (215, 215, 220, 255)
    f = _icon_font(24 if len(txt) >= 3 else 30)
    try:
        b = d.textbbox((0, 0), txt, font=f)
        x = (W - (b[2] - b[0])) / 2 - b[0]
        y = (H - (b[3] - b[1])) / 2 - b[1]
        d.text((x, y), txt, font=f, fill=col)
        if temp is not None:
            fd = _icon_font(16)
            db = d.textbbox((0, 0), "°", font=fd)
            d.text((x + b[2] - b[0] + 2, y + 2), "°", font=fd, fill=col)
    except Exception:
        d.text((W // 2 - 12, H // 2 - 14), txt, fill=col)
    return img


def run_tray(stop_evt, state):
    try:
        import pystray
    except ImportError:
        log("未安装 pystray，托盘不可用")
        return
    menu = pystray.Menu(
        pystray.MenuItem("暂停", lambda ic, it: state.update(paused=True),
                         checked=lambda it: state.get("paused", False), default=True),
        pystray.MenuItem("继续", lambda ic, it: state.update(paused=False),
                         checked=lambda it: not state.get("paused", False)),
        pystray.MenuItem("重载配置", lambda ic, it: state.update(reload=True)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", lambda ic, it: (state.update(quit=True),
                                                 stop_evt.set(), ic.stop())),
    )
    icon = pystray.Icon("lc420", make_icon_img(0, None),
                        "LC420 Meter：CPU 温度灯条", menu)
    state["icon"] = icon
    icon.run()


def refresh_tray(state, level, temp):
    icon = state.get("icon")
    if not icon:
        return
    try:
        key = (level, None if temp is None else int(temp))
        if state.get("icon_key") != key:
            icon.icon = make_icon_img(level, temp)
            if temp is None:
                tstr = "读取中"
            else:
                tstr = "%.0f°C · %d/5 格" % (temp, level)
            icon.title = "LC420 Meter — CPU " + tstr + \
                ("（已暂停）" if state.get("paused") else "")
            state["icon_key"] = key
    except Exception:
        pass


# ---------------------------------------------------------------- 主逻辑
def level_for(temp, thresholds):
    lv = 0
    for t in thresholds:
        if temp >= t:
            lv += 1
        else:
            break
    return lv


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)


def main():
    global CURRENT_COLORS
    cfg = load_config()
    CURRENT_COLORS = list(cfg["colors"])

    # 单实例：同目录再启动直接退出
    mutex = _k32.CreateMutexW(None, False, "Local\\lc420_meter_instance")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log("已有实例在运行，退出")
        return 0

    # test_mode 不需要管理员；正式模式必须管理员（RMSDK 驱动要求）
    if not cfg["test_mode"] and not is_admin():
        log("需要管理员权限读取 CPU 温度，正在请求提权……")
        exe = sys.executable
        w = "w" if os.path.basename(exe).lower().startswith("pythonw") else ""
        ps = ("Start-Process -FilePath '%s' -ArgumentList '%s' -Verb RunAs -WindowStyle %s"
              % (exe, os.path.abspath(__file__), "Hidden" if w else "Normal"))
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=120)
        except Exception as e:
            log("提权启动失败: %s" % e)
            return 1
        return 0

    src = TestSource() if cfg["test_mode"] else TempSource()
    meter = Meter()
    if not meter.open():
        log("未找到 LC420（USB %04X:%04X 接口2）——开机时 USB 可能晚就绪，正在等待…" % (VID, PID))

    stop_evt = threading.Event()
    state = {"paused": False, "reload": False, "quit": False}
    threading.Thread(target=run_tray, args=(stop_evt, state), daemon=True).start()

    connected = meter.dev is not None
    if connected:
        meter.init_seq()
        log("LC420 已连接，温度源就绪（test_mode=%s）" % cfg["test_mode"])

    last_level, last_write, fails, t_err = -1, 0.0, 0, 0.0
    try:
        cfg_mtime = os.path.getmtime(CONFIG_PATH)
    except OSError:
        cfg_mtime = 0.0
    try:
        while not stop_evt.is_set():
            try:  # 配置文件被修改时自动重载
                m = os.path.getmtime(CONFIG_PATH)
                if m != cfg_mtime:
                    cfg_mtime = m
                    state["reload"] = True
            except OSError:
                pass
            if state.pop("reload", False):
                cfg = load_config()
                CURRENT_COLORS = list(cfg["colors"])
                last_level = -1
                log("配置已重载")
            if state["paused"]:
                stop_evt.wait(0.5)
                continue

            if not connected:  # 等待 LC420 USB 枚举就绪（开机常见）
                if meter.open():
                    meter.init_seq()
                    connected = True
                    last_level = -1
                    log("LC420 已连接，温度源就绪（test_mode=%s）" % cfg["test_mode"])
                else:
                    stop_evt.wait(3.0)
                    continue

            now = time.time()
            temp = None if now - t_err < 5 else src.read()
            if temp is None:
                t_err = now
                fails += 1
                if fails in (1, 5, 20):
                    log("温度读取失败 ×%d" % fails)
                refresh_tray(state, 0 if last_level < 0 else last_level, None)
                stop_evt.wait(2.0)
                continue
            fails = 0
            temp += float(cfg["calibration_offset"])
            level = level_for(temp, cfg["thresholds"])
            if level != last_level or now - last_write >= cfg["min_refresh_seconds"]:
                try:
                    meter.set_level(level)
                    if level != last_level:
                        log("%.1f°C -> %d/5 格" % (temp, level))
                    last_level, last_write = level, now
                except Exception as e:
                    log("写灯条失败，尝试重开设备: %s" % e)
                    meter.close()
                    connected = False
                    time.sleep(1.0)
            refresh_tray(state, level, temp)
            stop_evt.wait(max(0.5, cfg["poll_seconds"]))
    except KeyboardInterrupt:
        pass
    finally:
        log("退出前熄灭灯条")
        try:
            meter.set_level(0)
        except Exception:
            pass
        meter.close()
        if state.get("icon"):
            try:
                state["icon"].stop()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        import traceback
        log("致命错误:\n" + traceback.format_exc())
        raise

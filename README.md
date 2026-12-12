<p align="center">
  <img src="assets/pulsedeck_emblem.png" width="140" alt="PulseDeck">
</p>

<h1 align="center">PulseDeck</h1>

<p align="center">
  <b>Your PC's pulse — right on the taskbar.</b><br>
  A lightweight system monitor that sits <b>on</b> your Windows 10/11 taskbar
  (or floats just above it) — always visible, never in the way. <b>Free.</b>
</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9P128R4SVXLC">
    <img src="https://img.shields.io/badge/Microsoft%20Store-Get%20PulseDeck-0078D6?style=for-the-badge&logo=microsoftstore&logoColor=white" alt="Get from Microsoft Store">
  </a>
  <a href="../../releases/latest">
    <img src="https://img.shields.io/badge/Direct%20Download-Installer%20%2F%20Portable-3fb950?style=for-the-badge&logo=github&logoColor=white" alt="Direct Download">
  </a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white" alt="Windows">
  <img src="https://img.shields.io/badge/version-2.16.0-3fb950" alt="v2.16.0">
  <img src="https://img.shields.io/badge/price-Free-brightgreen" alt="Free">
  <img src="https://img.shields.io/badge/languages-8-blueviolet" alt="8 languages">
  <img src="https://img.shields.io/badge/themes-10-orange" alt="10 themes">
</p>

![PulseDeck](assets/promo_banner.png)

<p align="center">
  <img src="assets/demo.gif" alt="PulseDeck live demo" width="92%">
</p>

<p align="center">
  <img src="store/screenshots_v27/1_system.png" width="32%" alt="System info with brand logos">
  <img src="store/screenshots_v27/2_metrics.png" width="32%" alt="Customize — drag to reorder metrics">
</p>

---

## ✨ Features

### 🆕 What's new in 2.16
- **Glass bar (new default look)** — compact and taskbar-height, with a
  small muted label (*CPU · 4.5 GHz*), a big coloured value and a **live
  mini graph** for CPU, RAM, GPU and network (blue, green, purple,
  orange — red over 85%), hover highlight per metric and the weather
  city under the temperature. The background is **fully transparent** by
  default — the cells float on the taskbar with hairline separators, no
  dark box, colours adapted to light taskbars; turn transparency off
  for a dark glass pill. Prefer the old look? Settings → Appearance →
  Bar style → *Classic*.
- **Tools tab, reorganised** — **61 tools** with search-as-you-type
  (accent-insensitive), category chips, **★ favorites** pinned to the top,
  a description under every tool, and an orange *confirmation* badge on the
  tools that ask first.
- **Five new tools** — **Port checker** (which app is using a port, close it
  after confirmation), **Apply DNS** (the fastest resolver from DNS Boost,
  applied with one click and one-click revert — not in the Store version),
  **SHA-256 file check**, **QR generator** and **password generator** —
  all local, nothing leaves your PC.
- **Three more tools** — **Image converter** (many images to WebP/JPG/PNG
  with max width + quality, originals untouched), **Pomodoro** focus
  timer with the countdown on the bar itself, and **Restore & system
  check** (restore point + SFC/DISM repair scan, one UAC prompt each —
  not in the Store version).
- **Safer confirmations** — Clear Temp and Empty Recycle Bin first show how
  much will be freed (size + file count, counted live); every confirmation
  gets a specific button, **Esc = cancel**, and Enter never confirms.
- **Connection monitor, explained once** — a one-time card explains the
  ping monitor with *Keep it on / Turn it off*.

### Live metrics
- **CPU** — usage % (+ clock speed in GHz)
- **RAM** — usage % and **used / total GB**
- **GPU** — usage % + **VRAM used / total GB** *(via Windows performance counters — no extra tools)*
- **Network** — real-time upload ▲ / download ▼ (MB/s **or** Mbps)
- **Wi-Fi** — signal %, with band, channel and link speed on hover
- **Disk** — read **R** / write **W** speed, **+ per-drive space %** (C:, D: …)
- **Battery** — % with ⚡ charging indicator (laptops only)

### 🆕 Hover details (v2.4)
Point at any metric for a popup panel:
- **CPU** → top processes + per-core bars · **RAM** → top processes (GB)
- **GPU** → VRAM used / total · **Network** → session ↑↓ totals
- **Disk** → read/write **per physical disk** · **Drives** → used / free / total
- Toggle it on/off from the menu (**Hover details**)

### 🆕 History & data usage (v2.12)
- **A week of history** — CPU, RAM, GPU and network charted over the last
  **hour / 24 hours / 7 days**, kept across restarts. Times PulseDeck wasn't
  running show as gaps, never as invented data.
- **Data usage** — up/down totals for today, this month and the last 30 days,
  plus an optional **monthly limit** that warns at 80% and 100%.
- **Drive health** — SMART status per physical disk (temperature and wear too,
  where Windows allows reading them).

### 🆕 Is it the internet, or is it me? (v2.15)
- **Packet loss & outages** — a tiny ping every 3 s measures packet loss and
  jitter, and the History tab charts every outage: *"14:02 – 14:09 · 7 min ·
  Internet down"* (or *Network disconnected* when it was your own Wi-Fi/cable).
- **Wi-Fi on the bar** — signal strength; hover for network, band (2.4/5/6 GHz),
  channel, Wi-Fi generation and link speed.
- **What's filling the disk?** — folder sizes with bars, click to dig in,
  plus the 50 largest files. Never deletes anything.
- **Battery health** — how much capacity your laptop battery has left, and how
  it fell over time.

### Who did that? · Speed test (v2.14)
- **Spike culprits** — during a CPU or RAM spike the History tab records which
  process caused it; hover the graph to see e.g. `⚠ MsMpEng.exe 81%`.
- **Speed test** — download, upload, ping and jitter against Cloudflare, with
  your recent results (uses up to ~290 MB; says so first).
- **Faster and lighter** — about twice as quick to start, ~4× less work per
  refresh.

### 🆕 Handy tools (v2.13)
- **Colour picker** (`Win+Shift+C`) — magnify any pixel and copy its HEX.
- **Always on top** (`Win+Ctrl+T`) — pin the window you're using above the rest.
- **Bulk rename** — find & replace or regex across many files, with a full
  preview and collision checks before anything is renamed.
- **61 built-in tools** in seven categories (cleanup, diagnostics,
  performance, utilities, network, system, superuser) — search, category
  chips and ★ favorites in Settings → Tools.

### Layout
- **Glass** (default, transparent background) or **Classic** bar style — switch in
  Settings → Appearance
- **Horizontal** (on the taskbar) or **Vertical** (stacked panel above the taskbar)
- **Two-row mode** — each metric shows its detail on top (e.g. `3.3 GHz`) and % below
- **Drag anywhere** (free positioning, lockable), adjustable **size**, **transparency**, **refresh rate**

### Smart display
- **Color warnings** — values turn red as load climbs over 85%
- **Mini graphs (sparklines)** — live history line per metric in the glass
  bar; optional CPU & RAM graphs in the classic style
- **10 color themes** including **gaming** styles:
  - Classic: Default · Ocean · Matrix · Amber · Mono
  - 🎮 Gaming: **Neon** · **Cyber** · **Inferno** · **Plasma** · **RGB** (animated rainbow wave!)
- **8 languages** — English · Ελληνικά · Español · Deutsch · Français · Italiano · Português · Русский (auto-detected)

### Behaves like part of the taskbar
- **On the taskbar** — sits *inside* the taskbar band, in the empty space next to
  your icons, and stays put even when you click the taskbar
- **Above the taskbar** — or float as a thin strip just above it (rock-solid)
- One toggle in the menu switches between the two
- Transparent, always on top, blends with the taskbar
- **Hides in fullscreen** — disappears with the taskbar during games/videos, reappears on Alt-Tab (like the clock)

### Convenience
- **Start with Windows** — one-click auto-start toggle
- **Single instance** — never opens twice
- **Portable** — settings travel next to the .exe (USB-friendly)
- **Digitally signed** by *Fokion Papanikolaou*

---

## 🚀 Installation

### Option A — Installer (recommended)
1. Run **`PulseDeck-Setup.exe`**
2. Follow the wizard (optionally enable "Start with Windows")
3. The widget appears on your taskbar

### Option B — Portable
1. Copy **`PulseDeck.exe`** anywhere (folder, USB stick…)
2. Double-click to run — settings are saved as `config.json` right next to it

> **First launch:** Windows SmartScreen may show a warning for new apps.
> Click **More info → Run anyway**. The app is digitally signed.

---

## 🖱️ Usage

All settings live in the **system-tray icon** (notification area, bottom-right —
you may need to expand the hidden-icons ▲ arrow):

| Action | Result |
|---|---|
| **Right-click the tray icon** | Open the full settings menu |
| Left-click + drag the widget | Move it (when not in transparent mode) |

By default the widget uses the **glass** style on a fully transparent
background — compact metric cells floating on the taskbar, no background
box (turn transparency off for a dark glass pill). Switch to **Classic**
in Settings → Appearance for the original icon-and-numbers overlay. On first launch a banner
points you to the tray icon, and a one-time card explains the connection
(ping) monitor.

### Settings menu
- **Metrics** — show/hide CPU, RAM, GPU, Network, Disk, Battery
- **Details** — CPU speed (GHz), RAM in GB
- **Layout** — Horizontal / Vertical + Two-row (stacked) toggle
- **Position** — left / center / right
- **On the taskbar** — sit *inside* the taskbar band, or float just above it
- **Size** — small / normal / large
- **Opacity** — 50% – 100%
- **Refresh** — 0.5s – 5s
- **Network unit** — MB/s (bytes) or Mbps (bits)
- **Theme** — 10 color schemes (incl. gaming + RGB)
- **Language** — 8 languages
- **Bar style** — Glass / Classic
- **Mini graphs** — toggle sparklines (classic style)
- **Tools** — 61 tools with search, categories and ★ favorites
- **Hide in fullscreen** — taskbar-like behavior
- **Start with Windows** — auto-start toggle
- **💜 Donate** — support development

---

## 🎮 Gaming themes

Tray icon → **Theme** and pick a gaming style:
- **Neon** — bright neon-green readouts
- **Cyber** — cyberpunk cyan + magenta
- **Inferno** — fiery orange/red
- **Plasma** — purple plasma glow
- **RGB** — animated rainbow wave that flows across all metrics 🌈

---

## 💜 Support / Donate

This widget is **free**. If you enjoy it, consider a small donation —
tray icon → **Donate**:
- **PayPal:** https://www.paypal.com/donate/?hosted_button_id=PHZG592VLQAFA
- **Revolut:** https://revolut.me/fokionpap

Thank you! 🙏

---

## 💻 Requirements
- Windows 10 / 11 (64-bit)
- No other dependencies

---

## ❓ FAQ

**Does it slow down my PC?**
No — tiny CPU usage and about 30 MB of RAM (it hands idle memory back to Windows).

**Where does the GPU usage come from?**
Windows performance counters (the same source as Task Manager). No external tools
needed, and it works regardless of your Windows display language.

**Why is the network speed lower than my plan?**
The widget shows **MB/s** (megabytes) by default; ISPs advertise **Mbps** (megabits).
1 MB/s = 8 Mbps. Switch to *Mbps* in the menu to match speed-test numbers.

**The numbers turned red?**
That's the load warning — red means the resource is heavily used.

**Where are my settings stored?**
Portable: `config.json` next to the .exe. Installed: `%APPDATA%\PulseDeck\`.

**How do I remove it?**
Right-click → Close to quit. Use the installer's uninstaller, or just delete the
portable .exe and its `config.json`.

---

## 🛠️ Build from source

Requires **Python 3.11+** on **Windows**.

```powershell
# 1) dependencies (pinned versions in requirements.txt)
pip install -r requirements.txt

# 2) (optional) regenerate icons & banner
python make_icons.py
python make_menu_icons.py
python make_app_icon.py
python make_promo.py

# 3) Python 3.14 ships Tcl/Tk 9 inside zip archives (Tcl zipfs), which
#    PyInstaller does not yet collect - unpack them so the tkinter runtime
#    hook finds the _tcl_data / _tk_data folders it expects.
python -c "import zipfile,sys,os;st='build_tcl9';[zipfile.ZipFile(os.path.join(sys.prefix,'tcl',z)).extractall(st) for z in os.listdir(os.path.join(sys.prefix,'tcl')) if z.startswith(('libtcl','libtk')) and z.endswith('.zip')]"

# 4) build: --onefile for the portable exe (dist\PulseDeck.exe),
#    --onedir for the installer and Store package (dist\PulseDeck\ + _internal\)
$opts = @('--noconfirm', '--windowed', '--name', 'PulseDeck',
  '--icon', 'app.ico', '--add-data', 'icons;icons', '--add-data', 'app.ico;.', '--add-data', 'lhm;lhm',
  '--add-data', 'build_tcl9/tcl_library;_tcl_data', '--add-data', 'build_tcl9/tk_library;_tk_data',
  '--hidden-import', 'pystray._win32', '--hidden-import', 'clr_loader', '--hidden-import', 'pythonnet')
pyinstaller @opts --onefile taskbar_widget.py
pyinstaller @opts --onedir  taskbar_widget.py

# 5) (optional) build the installer from dist\PulseDeck\ — needs Inno Setup 6
ISCC installer.iss
```

The installer and the Store package use the one-folder build because it runs
from its own folder; the single-file build unpacks itself to `%TEMP%` on every
start, where Storage Sense and temp cleaners can delete files while it runs
(it notices and restarts itself if that happens).

`lhm/` bundles [LibreHardwareMonitorLib](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)
(MPL 2.0, used unmodified) for AMD/Intel GPU temperature — no admin needed
to read it. See [THIRD_PARTY.txt](THIRD_PARTY.txt) for attribution.

The portable `dist\PulseDeck.exe` runs with no install; settings are saved as
`config.json` next to it.

---

## 🤝 Contributing
Bug reports, ideas and translations are all welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
Found a security issue? Please report it privately — details in [SECURITY.md](SECURITY.md).

## 📜 License
See [LICENSE.txt](LICENSE.txt). Third-party notices in [THIRD_PARTY.txt](THIRD_PARTY.txt).
Privacy policy: [PRIVACY.md](PRIVACY.md). Full version history: [CHANGELOG.md](CHANGELOG.md).

© 2026 Fokion Papanikolaou. All rights reserved.

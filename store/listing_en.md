# PulseDeck — Store Listing (English)

## App name
PulseDeck — System Monitor & PC Tools

## Subtitle / Short description (max 200 chars)
Live CPU, GPU, RAM, network & weather on your taskbar — plus 61 Windows tools, a DNS speed test and a live bottleneck check. Free, no ads.

## Description (max 10,000 chars)
**PulseDeck** turns your Windows taskbar into a live system dashboard — and a handy toolbox. Tiny, transparent, always visible, never in the way.

See your **CPU, GPU, RAM, Network** speed and even the **weather** at a glance, without ever opening Task Manager. Then open the menu for a full **System** report, a **bottleneck** check, a one-tap **Tools** drawer and a built-in **DNS speed test**.

### ✨ Live on your taskbar
• **CPU** — usage % and live clock speed (GHz)
• **RAM** — used / total GB, plus % load
• **GPU** — usage % and VRAM used / total *(via Windows counters — no extra drivers)*
• **Network** — real-time upload ▲ / download ▼ (MB/s or Mbps)
• **Disk** — read / write speed and per-drive space %
• **Battery** — % with charging indicator (laptops)
• **Weather** — temperature with a 3-day forecast on hover
• Show **icons or text** (CPU/GPU/RAM…) — your choice
• **Glass pill bar** (new in 2.16) — coloured values with live mini graphs for CPU, RAM, GPU and network; the classic icon bar is one setting away

### 🩺 Live bottleneck analysis  *(new)*
See at a glance which component is holding your PC back — **CPU, GPU, RAM, VRAM or Disk** — with a colour-coded "limiting factor" that updates in real time. A per-core check even catches single-thread loads that hide behind a low average.

### 🧰 Tools — 61 shortcuts and utilities in one place
One tap to Disk Cleanup, Memory check, Task Manager, Resource Monitor, Power options, Startup apps, Windows Update, Device Manager and more — organised in categories, with search and a list-or-tiles view. Plus safe one-click actions: clear Temp, empty Recycle Bin, flush DNS, and a **Startup Manager** that lists everything launching at boot and flags entries whose target no longer exists.

### 🎨 Handy tools  *(new)*
A **colour picker** (Win+Shift+C) that magnifies any pixel and copies its colour as HEX, **Always on top** (Win+Ctrl+T) to pin the window you're using above the rest, and a **bulk rename** with find & replace or regex — showing a full preview, with collision checks, before anything is renamed.

### 🚀 DNS Boost — find your fastest DNS  *(new)*
Benchmarks 15 popular resolvers (Cloudflare, Google, Quad9, OpenDNS, AdGuard, Mullvad…) over **IPv4 and IPv6**, ranks them by latency, and shows **your current DNS** for comparison. In this Store version you copy the winner and apply it in Windows' own network settings (one-click apply is in the direct-download version — the Store sandbox blocks it).

### 🖥️ Full System report
Detailed read-only snapshot of your machine: CPU, RAM (per-module speed/vendor), GPU, **motherboard + BIOS**, monitors, audio, storage and network — each with a brand logo. One-tap "Copy all" for support tickets.

### 📈 History — a week, not 60 seconds  *(new)*
Task Manager forgets everything older than about a minute. PulseDeck charts **CPU, RAM, GPU and network over the last hour, 24 hours or 7 days**, kept across restarts — so "why was the PC pinned at 3am?" finally has an answer. Times PulseDeck wasn't running show as gaps, never as invented data.

### 📊 Data usage & drive health  *(new)*
Upload/download totals for **today, this month and the last 30 days**, with an optional **monthly limit** that warns at 80% and 100% — useful on tethering or metered broadband. Plus **SMART health** for every physical disk, and an estimated CPU + GPU power-draw cell.

### 👁️ Hover for details
Point at any metric for a clean popup: top processes, per-core bars, VRAM used/total, network session totals, per-disk I/O, full weather.

### 🎨 Make it yours
• Sit **on** the taskbar or float **just above** it — one toggle
• Drag anywhere; lock its position
• **10 color themes** including gaming styles (Neon, Cyber, Inferno, Plasma, animated RGB)
• 3 sizes, adjustable transparency and refresh rate
• Resizable settings window

### 🌐 8 languages
English · Ελληνικά · Español · Deutsch · Français · Italiano · Português · Русский — auto-detected.

### ⚡ Designed to disappear
• Hides with the taskbar in fullscreen games and videos — back on Alt-Tab, like the clock
• Single instance, lightweight (about 30 MB RAM, tiny CPU)
• Optional start with Windows

### 💜 Free, forever — no ads, no tracking
PulseDeck is **free**. If it earns a spot on your taskbar, a Donate link in the tray menu (PayPal / Revolut) keeps it growing. A quick ⭐ review helps even more.

---
Made by Fokion Papanikolaou.

## What's new (release notes)
**v2.16.1 — security & reliability fixes**
• **Security hardening** — system tools are now launched by absolute path, and the bundled hardware-monitor libraries are verified by SHA-256 hash before they load; a tampered file disables the sensors instead of running
• **Safer network checks** — the DNS benchmark uses a random transaction ID and ignores answers from the wrong server; the public-IP lookup is capped like every other network call
• **Image converter guard** — an explicit decompression limit for images you open
• Build dependencies fully pinned and every change now runs through automated CI checks
• No new features and no settings change — a patch release that delivers the security work merged since 2.16.0

**v2.16.0 — a new look and eight new tools**
• **Glass pill bar** — the widget now sits in a dark glass pill with a coloured value and a live mini graph for CPU, RAM, GPU and network (red over 85%); prefer the old look? Settings → Appearance → *Classic*
• **61 tools, reorganised** — search as you type (accents optional), category chips, ★ favorites pinned to the top, a description under every tool
• **New tools** — port checker (which app is using a port?), SHA-256 file check, QR generator, password generator, batch image converter (WebP/JPG/PNG, originals untouched) and a Pomodoro timer with the countdown on the bar itself — all local, nothing leaves your PC
• **Safer confirmations** — Clear Temp and Empty Recycle Bin first show how much will be freed (size + file count); Esc cancels, Enter never confirms
• **Connection monitor, explained once** — a one-time card explains the ping monitor, with *Keep it on / Turn it off*
• Note: *Apply DNS* and *Restore & system check* are not in this Store version — the sandbox blocks admin tools; they are in the direct-download version

**v2.15.0 — is it the internet, or is it me?**
• **Packet loss & outages** — a tiny ping every 3 seconds measures packet loss and jitter; the History tab charts every outage with its time and length, and tells "Internet down" apart from "Network disconnected". Can be switched off
• **Wi-Fi on the bar** — signal strength; hover for network, band (2.4/5/6 GHz), channel, Wi-Fi generation and link speed
• **What's filling the disk?** (Tools → Cleanup) — folder sizes with bars, click to dig in, plus the 50 largest files; never deletes anything
• **Battery health** (Tools → Diagnostics, laptops) — how much capacity is left, wear, charge cycles and a chart of how it changed
• Fixed: on a PC left on for days, Windows' Storage Sense could delete PulseDeck's working files, so icons, the tray menu and the weather disappeared — the app now runs from its own folder
• Fixed: the built-in "Clear Temp files" no longer breaks programs that are running
• Refreshed settings: pill-shaped tabs and buttons, no leftover English, disk speed shown in MB/s, and auto-start no longer left pointing at a removed copy

**v2.14.1**
• Fixed: opening the System tab, running the speed test or the DNS test, or hovering the Network tooltip no longer leaves a small Windows resource behind every time
• Fixed: the AMD/Intel GPU-temperature reader no longer starts twice

**v2.14.0 — who did that?**
• **Spike culprits** — hover the History graph during a CPU or RAM spike to see which program caused it (e.g. "MsMpEng.exe 81%"); spikes are marked so you know where to look
• **Speed test** (Tools → Network) — download, upload, ping and jitter against Cloudflare, with your recent results; it tells you up front how much data it uses
• **About twice as fast to start and much lighter on every refresh** — the slow network counter read moved off the screen-drawing thread
• **Diagnostics log** (About → Diagnostics log) — silent when all is well, records what went wrong when something does, for bug reports
• Latency is only measured while you look at the Network tooltip, instead of every 3 seconds all day
• Fixes: a damaged settings file can no longer stop the app from starting; settings are saved safely even if the PC loses power mid-save; the per-drive space cells have a picker again (Metrics tab)


## Search keywords (up to 7)
system monitor · cpu gpu ram monitor · taskbar widget · dns benchmark · pc tools · network monitor · hardware monitor

## Features (short bullets, up to 20)
• Live CPU, GPU, RAM, Network & Weather on the taskbar
• Live bottleneck check — CPU/GPU/RAM/VRAM/Disk limiting factor
• Tools: 61 one-tap shortcuts and utilities in one drawer
• DNS Boost: benchmark 15 resolvers (IPv4 + IPv6) vs your current DNS
• Full System report with brand logos and Copy-all
• Show icons or text labels on the bar
• Hover any metric for top processes, per-core load and details
• GPU usage + VRAM used / total via Windows counters
• Per-drive space (C:, D: …) and per-disk I/O on hover
• History: CPU/RAM/GPU/network over the last hour, 24 h or 7 days
• Data usage totals with an optional monthly limit and warnings
• Colour picker, Always on top, bulk rename and drive health (SMART)
• CPU + GPU power-draw estimate
• Sits ON the taskbar or floats just above it
• 10 themes including animated RGB
• 8 languages with auto-detect
• Light on memory — about 30 MB, down from ~130 MB before v2.11
• Hides in fullscreen games and videos
• Optional start with Windows
• Free — no ads, no tracking

## Category
Utilities & tools

## Subcategory
System utilities

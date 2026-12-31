# Changelog

All notable changes to **PulseDeck** are documented here.

---

## [Unreleased]

---

## [2.16.1] — 2026-12-31 — *Security & reliability patch*

A patch release: no new features. It ships the security hardening that
was merged after 2.16.0 had already been released (PR #21, 2026-12-17,
and PR #22, 2026-12-31), so those fixes now reach every user.

### Security
- **Absolute paths for system executables (H1).** Every `subprocess`
  launch now resolves PowerShell, Explorer, `nvidia-smi` and the other
  system tools by absolute path (System32 helpers), so a malicious
  executable planted in the working folder can no longer be picked up
  by name. The Explorer-restart fallback was the last bare-name launch
  left and now uses the same absolute path (N1).
- **Bundled DLLs verified before loading (H2).** The SHA-256 hashes of
  all seven LibreHardwareMonitor DLLs are embedded in the code and
  verified at runtime before any of them loads; on a mismatch the
  hardware sensors are disabled instead of loading a tampered library.
  (2.16.0 only recorded the hashes in `lhm/SHA256SUMS.txt`.)
- **Dependencies pinned (H3).** Direct dependencies carry exact pins
  in `requirements.txt`, with `requirements-lock.txt` alongside.
- DNS benchmark now uses a cryptographically random transaction ID
  (`secrets`) and ignores answers that do not come from the server that
  was queried (audit 2026-12-31, L1).
- Public-IP lookup (ipify) now caps the response at 1 MB, like every
  other HTTP call in the app (M6).
- Image converter sets an explicit Pillow decompression limit
  (100 megapixels) for user-picked images (L4).
- `.gitignore` now also covers `*.key`, `*.pem`, `*.p12` and `.env.*`
  so private keys and env variants can never be committed by accident
  (L2).

### Added
- GitHub Actions CI: byte-compiles every Python file and runs the
  H1–H3 smoke test on a Windows runner for every push and pull request.
  The smoke test no longer depends on a developer-machine path, so it
  runs anywhere.

---

## [2.16.0] — 2026-12-12 — *A new look, eight new tools*

PulseDeck gets a new face — a compact glass bar with live mini graphs
on a transparent background — and
a much bigger toolbox: eight new tools (61 total), a Tools tab with
search and favorites, and delete confirmations that show exactly what
will be freed before you agree.

### Added
- **Glass bar style (new default).** A compact, taskbar-height bar: each
  metric shows a small muted label (e.g. *CPU · 4.5 GHz*), a big coloured
  value and a live mini graph (sparkline) for CPU, RAM, GPU and network —
  blue, green, purple and orange, turning red over 85% load, with a hover
  highlight and tooltip that catch over the whole bar surface (pointer
  polling — no dead zones in gaps or padding), arrows-only network
  rates and the weather city under the
  temperature. RAM and VRAM labels show used/total (e.g. *RAM · 9/18*,
  *GPU · 1.2/8*). By default the background is fully transparent:
  the cells float directly on the taskbar (adaptive chroma key, colours
  adjusted for light taskbars) with no separators and no dark box;
  turn transparency off for a dark glass pill instead (the opacity
  setting is that dark background's opacity, and transparency/opacity
  changes in Settings now apply immediately). Icons everywhere are now
  big, clean, colourful emoji with no tiles — Settings sidebar, Metrics
  rows, System section headers, category chips and all 61 tools in list
  and tile view (RAM is a memory ruler, GPU a drawn graphics card with
  fan and gold PCIe contacts) — rendered as colour images from the
  Windows colour-emoji font, since Tk text glyphs come out monochrome,
  so nothing washes out against the dark background. Each icon is
  normalized to the same optical size (~36-42px, cropped to its real
  content with a safety margin, centred in its column) so none render
  tiny or clipped, with clearer glyphs where the original was small
  (Appearance 🎨, Network 🌐, Disk 💾, Power ⚡). A full icon audit
  replaced every glyph the Windows emoji font renders grey/monochrome
  (gear, wrench, trash, monitor, stopwatch, mouse) with colourful
  equivalents or drawn Pillow icons — a blue-teal gear for General, a
  green circuit-board for the motherboard (distinct from the monitor),
  a red trash can in delete confirmations — and gave all 61 tools
  unique colourful icons; page/panel headers, the About links,
  confirmations and toasts now use the same colour-icon rendering
  instead of monochrome text glyphs. A final pass replaced the last
  small/unclear glyphs with drawn colourful icons: stacked storage
  cylinders (Storage + Storage settings), a speedometer (Optimize
  drives), the red trash can (Empty Recycle Bin), a pipette with a
  colour drop (Colour picker), a name tag (Bulk rename) and a globe
  with a lightning bolt (DNS Boost).
  Rows are compact — no tall gaps around icons. Brand badges in the
  System tab are now clean drawn logos (MSI red italic, AMD arrow,
  AOC red pill, NVIDIA eye, Intel, ASUS, Samsung, LG, Dell, HP,
  Lenovo, Kingston, WD, Realtek, Microsoft and more, with a neutral
  pill for unknown brands) instead of crude black/red text boxes.
  Prefer the old look? Settings → Appearance → Bar style → *Classic*
  brings back the icon-and-numbers bar exactly as before, including the
  opt-in mini graphs setting.
- **Five new tools (58 total).** *Port checker* — type a port, see which
  app is using it (name, PID, path, protocol) and close it after a
  confirmation; system processes and PulseDeck itself are protected.
  *Apply DNS* — DNS Boost can now apply the fastest resolver with one
  click (one UAC prompt, active adapters only) and revert to automatic
  just as easily; hidden in the Microsoft Store version, where the
  sandbox blocks it. *SHA-256 file check* — pick a file, its hash is
  calculated locally and compared with the expected one. *QR generator* —
  link or text to a QR code, copy the image or save PNG (new pure-Python
  `segno` dependency). *Password generator* — length slider, symbols
  toggle, strength meter, copy with the clipboard auto-clearing after
  30 seconds. All five join the Tools tab with search, favorites,
  descriptions and all 8 languages; everything runs locally.
- **Three more tools (61 total).** *Image converter* — pick many images,
  convert to WebP/JPG/PNG with a max-width and quality slider, progress
  and a before/after size summary; originals are never touched (results
  go to a `converted` folder, existing names get a suffix), EXIF
  orientation is respected. *Pomodoro* — focus/break timer (15/25/50
  minutes + 5-minute break) with a progress ring; while it runs, the
  countdown also shows as a cell on the bar (both Glass and Classic),
  clicking it reopens the panel, and phase changes notify via tray,
  toast and sound. *Restore & system check* — create a restore point
  and run an SFC + DISM repair scan, each behind a confirmation and one
  UAC prompt, with the current stage and result shown in the panel (the
  scan keeps running if the panel closes); hidden in the Microsoft
  Store version. All three join the Tools tab with search, favorites,
  descriptions and all 8 languages.
- **Connection monitor, explained once.** The first launch after updating
  shows a small card above the taskbar explaining the ping monitor (a tiny
  ping to 1.1.1.1 every 3 seconds, about 2 MB a day, results stay on this
  PC), with the live ping and packet loss, and *Keep it on* / *Turn it off*
  buttons. It appears once — including for existing users, since the
  monitor arrived switched on in 2.15 — and never again after a choice.
  Anyone who already switched the monitor off in Settings won't see it.
  The setting itself still lives in Settings → History → Connection.

### Changed
- **Tools tab: search, categories and favorites.** The Tools tab (53
  tools) got its search box back — it filters as you type, matching the
  tool name and its description, ignoring accents (typing "καδος" finds
  "Κάδος"), with a clear button and Esc to reset. Category chips
  (*All*, *Favorites*, then the seven categories) filter the list and
  combine with the search. A star on every tool pins it to a *Favorites*
  section at the top of the *All* view (saved in settings, not repeated
  in its category). Each tool now shows its description under its name
  in list view, and the tools that ask for confirmation first (Clear
  Temp, Empty Recycle Bin, GPU reset, restart Explorer, hibernate,
  classic context menu) carry an orange *confirmation* badge — panel
  openers like DNS Boost and Speed Test are no longer colored as if
  they were destructive. List/tiles layout works with all of the above.
- **Confirmations that show what will be deleted.** Clear Temp and Empty
  Recycle Bin now scan first and show how much space will be freed and how
  many files are involved (counting up in the dialog), with a specific red
  *Delete* / *Empty bin* button instead of a generic *Yes*, and an
  "cannot be undone" warning. An empty Recycle Bin disables the button.
  Every confirmation dialog got the same treatment — icon, pill buttons,
  Esc cancels, and Enter never confirms, so the safe choice is the
  default. Non-destructive confirmations (restart Explorer, hibernate,
  context menu) use a blue button instead of red. The deletion logic
  itself is unchanged.

### Security
- **Hardening pass.** Update/weather HTTP responses are now capped at
  1 MB; SHA-256 hashes of the seven bundled third-party DLLs are recorded
  in `lhm/SHA256SUMS.txt`; build dependencies are pinned where the exact
  versions were documented (`requirements.txt`, plus the new pure-Python
  `segno` for the QR generator); and `.gitignore` now covers certificates,
  `.env`, MSIX packages and runtime data files so they can't be committed
  by accident. `SECURITY.md` documents the full attack surface, including
  the new admin tools.

---

## [2.15.0] — 2026-11-23 — *Is it the internet, or is it me?*

Your internet dropped out for a few minutes yesterday afternoon, and you'd
like to know whether that was a one-off. PulseDeck now keeps watch: packet
loss, outages and how long each one lasted, plus Wi-Fi on the bar, what is
filling your disk and how worn your laptop battery is. And a fix for a bug
that crept in when a PC stayed on for days.

### Added
- **Connection quality and outages.** A tiny ping to 1.1.1.1 every 3 seconds
  (8.8.8.8 when that one doesn't answer) measures **packet loss** and
  **jitter**, and notices when the line drops. The History tab gets a
  *Connection* chart: ping per minute, red marks where packets were lost,
  shaded bands for outages, and a list underneath — *"23/11 14:02 – 14:09 ·
  7 min · Internet down"*. An outage only counts after ~9 seconds without any
  answer, and it says whether your own network was disconnected (cable out,
  Wi-Fi off) or the internet beyond it was down. The Network tooltip now
  shows ping, jitter and packet loss over the last 5 minutes, or *"Offline
  since 14:02"*. The pings go out through Windows' own ICMP API, not by
  launching ping.exe (no process per ping, nothing to parse in the display
  language); where a network blocks ping, it times a TCP handshake instead
  so it doesn't read as offline. About 2 MB a day; switch it off under
  *History → Connection*. A PC that sleeps doesn't log the sleep as an
  outage.
- **Wi-Fi on the bar.** A new cell with signal strength; stacked mode shows
  the band (2.4 / 5 / 6 GHz) on top. Its tooltip has the network name,
  signal in % and dBm, band and channel, the Wi-Fi generation (Wi-Fi 6, 7…)
  and the link speed. Read straight from the Windows WLAN API, replacing a
  `netsh` launch every second while on Wi-Fi. Windows 11 treats the network
  name as location data, so it shows only if location is allowed for desktop
  apps; everything else works regardless.
- **What's filling the disk?** (Tools → Cleanup) Pick a drive or folder and
  see which folders take the most space, with bars and percentages; click to
  go deeper, ↗ to open it in File Explorer, or switch to the 50 largest
  files. It reads folder listings only (sizes come with them), skips
  junctions so nothing is counted twice, and counts OneDrive's online-only
  files separately since they take no space. Scanning ~56,000 files takes
  about 2.5 seconds. It never deletes anything.
- **Battery health** (Tools → Diagnostics, laptops only). How much of its
  original capacity the battery still holds, with a verdict, wear and charge
  cycles, and a chart of how capacity fell over the months. It reads Windows'
  own battery report, so it works without admin rights (the System tab's
  WMI route often doesn't for a standard user). *Save the full report* puts
  Windows' HTML report in your Downloads folder. The battery tooltip shows
  the health too.

### Fixed
- **Icons, tray menu and weather could vanish after a few days of uptime.**
  The installer and Store builds unpacked themselves to `%TEMP%` on every
  start and ran from there. Storage Sense (on by default in Windows 11), Disk
  Cleanup and temp cleaners delete what isn't locked in that folder, so a
  PulseDeck that had been running for days lost its icons the next time you
  changed a setting, then its tray menu (the image library was gone) and the
  weather. The diagnostics log of one real install recorded exactly that.
  Both builds now run from their own folder instead, which also means one
  process instead of two and no unpacking on every start. The portable exe
  is still a single file: it now notices when its unpacked files disappear
  and restarts itself cleanly.
- **PulseDeck's own *Clear Temp files* broke running programs** — including
  PulseDeck itself. It deleted folders whose files were in use as far as it
  could, which left a running app with half its files. Folders that a
  running program works from are now skipped whole.
- **Restarting itself left the new copy in the old one's folder.** When the
  taskbar restarts, PulseDeck relaunches itself; in the single-file build
  the new copy inherited the old one's environment and ran from the very
  folder that was about to be deleted. It now starts as a fresh copy, waits
  for the old one to exit instead of giving up at once, and can't get into a
  restart loop.
- **Disk speed on the bar was shown in bits** ("R 5.8 Mb") whenever the
  network was set to Mbps. The bits setting is for the network, where ISPs
  quote Mbps; disk throughput is now always MB/s, as in Task Manager.
- **The power cell's second line read "16 g"** — it was the GPU's watts. It
  says "GPU 16W" now, and no longer prints an internal word ("estimate") when
  there is no GPU reading.
- **"Start with Windows" could end up pointing at a deleted program.**
  Running a second copy (say, a portable exe tried from Downloads next to the
  installed one) took the auto-start entry over, and uninstalling left the
  entry behind. A copy now only takes the entry over when the program it
  points to is gone, and the uninstaller removes an entry that points into
  the folder it removes.
- In the Store build, *About → Diagnostics log* handed File Explorer a path
  that exists only inside the app's container; it opens the real folder now.
- *DNS Boost*'s how-to line ran off the window, and *Bulk rename*'s options
  and "Replace with" label were cut off in longer languages.

### Changed
- **Settings look:** the open tab is a cyan pill (a soft one on hover), and
  every button in the window is pill-shaped with smooth edges — including
  ones a page adds later, hover colours and relabelled buttons. A tool's own
  page (DNS Boost, the speed test, …) keeps *Tools* lit in the sidebar
  instead of none.
- Labels the settings still showed in English are translated in all 8
  languages: the bar cells' names, the background options, the temperature
  unit, and *Reset GPU driver* in Greek, Spanish and Portuguese.
- Pillow 13, PyInstaller 6.22.3, pythonnet 3.2.1, Python 3.14.10.
- The latency in the Network tooltip uses the same ICMP API, instead of
  launching ping.exe and parsing its output.
- The privacy policy describes the connection check, the two new files it
  keeps (`netquality.csv`, `outages.json`) and what the new tools read.

---

## [2.14.1] — 2026-09-30

### Fixed
- **Background tasks no longer leave a system handle behind every time.**
  Opening *Settings → System*, running the speed test or the DNS benchmark, and
  hovering the Network tooltip each start a short-lived helper that passed its
  result back to the window in a way that was never cleaned up: one kernel
  event handle left allocated per use, for good (20 opens of the System tab:
  +16 to +18). Each one is tiny, but in a widget that stays running for weeks
  the count only ever went up. The helpers now hand their results over without
  touching the window themselves, and the count stays flat.
- **The AMD/Intel GPU-temperature reader was opened twice** the first time a
  temperature was needed: the warm-up and the regular poll both started it,
  because loading .NET takes longer than one poll tick, and the first copy was
  never closed. It is opened once now.

---

## [2.14.0] — 2026-09-30 — *Who did that?*

The History tab could already show that the PC was pinned at 3 am; now it can
tell you which program did it. Plus an internet speed test, a leaner and
quicker app underneath, and a way to find out what went wrong when something
does.

### Added
- **"Who caused it?"** — during a CPU or RAM spike PulseDeck notes which
  process was responsible, and the History tab shows it when you hover the
  graph: *"20:47 · avg 85% · peak 93% · ⚠ MsMpEng.exe 81%"*. Minutes with a
  named culprit get a small marker so you can see where to look. Hovering any
  point shows that exact minute's values. The process scan costs ~0.4 s with a
  few hundred processes, so it only runs while the machine is already busy (CPU
  ≥ 70% or RAM ≥ 85%) — an idle PC never pays for it. A process is only named
  if it carries at least a fifth of the load; with many cores an absolute
  threshold would hide the culprit, since one maxed-out core is ~3% of a
  32-thread CPU.
- **Speed test** (Tools → Network) — download, upload, ping and jitter against
  Cloudflare's network, with live readings, a Cancel button and your last five
  results. It says up front how much data it can use (up to ~290 MB) and warns
  first if you are near a monthly data limit you set. Built around what the
  endpoint actually does: it refuses Python's default User-Agent, refuses very
  large single requests, and rate-limits in tiers after heavy use — so the test
  starts with 25 MB pieces and drops to 5 MB ones if the big pieces are
  refused, instead of failing. The result also names the Cloudflare site that
  answered (e.g. ATH).
- **Diagnostics log** (`pulsedeck.log`, next to your settings; *About →
  Diagnostics log* opens it). A healthy session writes nothing at all. It
  records a background task stopping, an uncaught error, and the first
  occurrence of each distinct error the app used to swallow silently — 243
  such places now leave a trace — each one once per session, never on every
  refresh. Capped at 256 KB with one rotated copy. It caught a real bug on its
  very first run (below).

### Changed
- **About twice as fast to start and ~4× lighter on every refresh.** The
  network counters were read on the UI thread every refresh; that one OS call
  walks every adapter (VPN tunnels, virtual switches…) and was 80% of the work
  per refresh. It now runs on its own thread. The CPU-frequency counter took
  ~350 ms to set up on the main thread at start-up; it now loads in the
  background. Measured in back-to-back runs: start-up ~600 → ~305 ms, each
  refresh ~7.8 → ~2.0 ms.
- **The network speed on the bar is divided by the time that really passed**,
  not the nominal refresh interval, so a late refresh no longer inflates it.
- **Latency is measured only when you look at it.** The ping to 1.1.1.1 for
  the Network tooltip used to run every 3 seconds whether or not anyone was
  looking — about 28,800 `ping.exe` launches a day. It now runs when the
  tooltip opens (at most every 10 s) and fills in a moment later.
- Removed the leftovers of the earthquake alerts (dropped in 2.8.5): ~490 lines
  of code that could no longer run. Old settings files are still cleaned up.
- Seven copies of the same scrollable-panel code are now one helper.
- The privacy policy now lists everything that touches the network — including
  DNS Boost and the latency check, which it had missed — and every file the
  app keeps on your PC.

### Fixed
- The History sampler's first readings after start-up were lost: its thread
  started before the data it reads existed. (Found by the new diagnostics log.)
- **A corrupt settings file could stop the app from starting.** `load_config`
  only guarded against *invalid* JSON; a file holding valid JSON that isn't an
  object (`null`, a list, a number — what a half-finished write or a sync tool
  can leave behind) raised a TypeError before the window ever opened. Same
  crash in the data-usage store. Both now fall back to defaults.
- **Settings are written atomically** (temp file + rename). An in-place write
  interrupted by a crash or power cut left a truncated config.json, which then
  silently reset every preference.
- **The per-drive space cells had no UI.** Their only picker was a tray submenu
  that stopped being shown when the tray menu was simplified, so a feature both
  the README and the Store listing advertise could only be enabled by hand
  editing config.json. There is now a drive picker in the Metrics tab, which is
  scrollable so the rows and the picker both fit.
- **Bulk rename** now flags a result longer than the 255-character filename
  limit as invalid, instead of previewing it in green and failing on apply.
- The performance-alerts checkbox was the one hardcoded English string left in
  the settings window; it is translated in all 8 languages now.
- Removed ~70 lines of dead tray-menu code that rebuilt nine discarded
  submenus on every menu open, one of which enumerated the drives.

---

## [2.13.0] — 2026-09-12 — *Three from the PowerToys shelf*

PulseDeck already borrowed Keep Awake, the dark/light switch and Environment
Variables from Microsoft PowerToys. Three more, written natively — no PowerToys
install needed, and they work the same whether or not you have it.

### Added
- **Colour picker** (Tools → Handy tools, or **Win+Shift+C**) — magnifies the
  pixels under the cursor and copies the colour as HEX. The screen is captured
  once when it opens and every reading comes from that bitmap, so the magnifier
  shows exact pixels and never samples PulseDeck's own overlay. A full-screen,
  invisible window swallows the click, so picking a colour doesn't also click
  whatever was underneath. Esc cancels.
- **Always on top** (Tools → Handy tools, or **Win+Ctrl+T**) — pins the window
  you're using above all others; press again to unpin. Windows owned by an
  elevated process can't be restyled by a normal-rights app, so the result is
  verified by reading the style back and you get told when one refuses.
- **Bulk rename** (Tools → Handy tools) — rename many files at once with find &
  replace or a regular expression. Nothing happens until you've seen the full
  preview: names that would become invalid or collide are flagged and skipped,
  and the rename runs through temporary names in two passes so swaps (a→b, b→a)
  and shifted sequences (1→2, 2→3) work instead of colliding. It will not
  overwrite a file that isn't part of the rename.
- **Global hotkeys** live on their own message-pump thread and are listed in
  General settings. The chords match PowerToys' own so muscle memory carries
  over — and if PowerToys (or anything else) already owns one, the settings
  page says so in orange and the tool still runs from its button. One switch
  turns all of them off.

---

## [2.12.0] — 2026-09-12 — *Now it remembers*

Task Manager forgets everything older than about a minute. PulseDeck now keeps
a week — so "why was the PC pinned at 3am?" and "how much data did I actually
use this month?" finally have answers.

### Added
- **History tab** — CPU, RAM, GPU and network charted over the **last hour, 24
  hours or 7 days**, kept across restarts. One point is recorded per minute
  (average plus the peak inside that minute, so short spikes don't average
  away). Stretches when PulseDeck wasn't running are drawn as **gaps** rather
  than a line connected straight across them — the graph never invents data it
  doesn't have. Costs about 400 KB of disk for a full week.
- **Data usage counter** — upload/download totals for **today, this month and
  the last 30 days**, with a 30-day bar chart. Set an optional **monthly limit**
  and PulseDeck warns once at 80% and again at 100%; the warning is tied to
  having set a limit rather than to the general alerts toggle, since typing a
  limit is itself the opt-in. Counter resets from a reboot or an adapter reset
  are detected instead of being logged as a huge negative jump.
- **Drive health (SMART)** in System → Drives — each physical disk now shows its
  Windows health status, and **temperature / wear / power-on hours when they are
  readable** (those three need administrator rights, which the tab says outright
  instead of quietly showing nothing).

### Fixed
- **Drive type and bus are now correct.** They came from `Win32_DiskDrive`,
  which reports every NVMe SSD as "SCSI" and leaves MediaType blank, so the
  app had been guessing SSD-vs-HDD from the model name. Both now come from
  `Get-PhysicalDisk`, which Windows fills in properly — NVMe drives read as
  **NVMe**, and an old spinning disk is correctly labelled **HDD** instead of
  being left blank.

---

## [2.11.0] — 2026-08-18 — *RAM got expensive, so we use less of it*

RAM prices are going one way, so this release goes the other: PulseDeck now
idles at roughly **16 MB instead of 128 MB** — about **87% less**. A system
monitor that hogs the system it monitors was never a great look.

### Changed
- **Idle memory: ~128 MB → ~16 MB.** Profiling each start-up stage showed the
  widget sat at a flat 128 MB, but almost all of it was *cold*: import-time
  data, Tk/Tcl internals and .NET metadata that are read once and then never
  touched again. The app now asks Windows to trim its working set once the UI
  has settled, every 5 minutes after that, and right after the Settings window
  closes (it builds hundreds of widgets plus the hardware scan). The hot set it
  actually ticks on is only ~16–20 MB, and anything genuinely needed again is
  faulted straight back. This lowers the physical RAM held — the number Task
  Manager shows — rather than the process's committed size.
- **The .NET GPU-temperature reader now loads on demand.** LibreHardwareMonitor's
  runtime costs ~35 MB and a couple of threads, and it was being loaded at
  start-up on every non-NVIDIA machine just in case a temperature got shown. It
  now stays unloaded until something actually wants one — the System tab or the
  GPU hover tooltip — and warms up on its own thread so the first reading lands
  about a second later. NVIDIA cards were never affected (they use `nvidia-smi`).

No features were removed to get here.

### Build
- Python 3.14 now ships Tcl/Tk **9** packed inside zip archives (Tcl zipfs)
  rather than as a plain directory tree, and PyInstaller does not collect
  them yet — its tkinter runtime hook aborts with `Tcl data directory ... not
  found`. The documented build now unpacks `libtcl*/libtk*.zip` from the
  Python install and feeds them in as `_tcl_data` / `_tk_data`.

---

## [2.10.1] — 2026-07-24

### Added
- **New hand-made icon artwork** for CPU, RAM, GPU, Ethernet, Wi-Fi, and
  Battery, plus refreshed weather icons — replacing the earlier procedurally
  drawn shapes with detailed source art, downscaled through the existing
  hand-made-override pipeline (`assets/icon_src/` → `make_icons.py`).
- **Wi-Fi signal strength** and **live network ping** (round-trip to
  1.1.1.1) in the Network hover tooltip — both parsed/measured in a way
  that's independent of the Windows display language.
- **Live CPU% on the tray icon's hover tooltip** — the icon image stays the
  PulseDeck logo; only the tooltip text updates, so Windows' own hover
  popup does the work with no custom mouse-tracking code. Unlike the bar
  itself, the tray is part of the taskbar's own surface, so this stays
  visible even when Start/Search/Notification Center are covering everything
  else (a shell z-order limitation with no app-level workaround).
- **Performance alerts** — a Windows toast (via the tray icon, same
  mechanism as the former quake alerts) when CPU or RAM stays at/above 90%,
  or battery drops to/below 15% while unplugged. Hysteresis (fires once,
  re-arms after dropping back under a lower threshold) avoids repeat spam.
  Off by default — toggle in General settings (🔔 Performance alerts).
- **Battery health report** button (System tab → Battery) — runs the
  built-in `powercfg /batteryreport` and opens the resulting HTML, which
  adds Windows' own multi-day usage/wear history on top of the live
  snapshot (health %, cycles, capacity) already shown there.
- **Three PowerToys-inspired tools** (all native, no PowerToys needed):
  **Keep awake** (Tools → Performance — while on, the PC won't sleep and the
  screen stays on; click again to turn off, auto-clears on exit),
  **Dark / light mode** one-click theme toggle (Tools → System; hidden in the
  MSIX build where registry virtualization would swallow it), and
  **Environment Variables** (Tools → Superuser — opens the Windows editor).
- **Weather auto-locate now prefers the Windows Location Service** (exact
  position, resolved entirely on the PC) over IP geolocation, falling back to
  the IP lookup when Location is off or no fix arrives. The city name for a
  system fix comes from a free reverse-geocoding call; the result is cached
  (1 h) so the location service isn't polled on every refresh. The MSIX
  manifest declares the normal `location` device capability.
- **Weather is back** — restored as an opt-in bar cell + its own "Weather"
  settings tab (°C/°F), auto-locating by IP. Earthquake alerts stay removed.
- **GPU temperature** on the bar/tooltip/System tab — NVIDIA via `nvidia-smi`
  (exact reading, already had this for power draw); **AMD and Intel now too**,
  via a bundled LibreHardwareMonitorLib (MPL 2.0, read-only, no admin needed).
- **Startup Manager** (Tools → Performance & Power) — one consolidated list of
  everything that launches at boot (HKCU/HKLM Run keys, both 32/64-bit views,
  plus the per-user and all-users Startup folders), each tagged with its
  source and flagged if the target no longer exists on disk. Per-user entries
  (HKCU, personal Startup folder) can be removed with one click and a confirm
  prompt; HKLM/all-users entries are shown read-only ("Needs admin") rather
  than silently failing.

### Fixed
- **The bar no longer hides while a borderless desktop app merely has
  focus.** The fullscreen detector used to infer "game/video in front"
  from the foreground window's geometry (exact-monitor rect), but
  borderless Electron-style apps (Claude, Discord, …) legitimately match
  that shape while the taskbar is still showing — so focusing one hid the
  bar for as long as you typed in it. The detector now probes what is
  visually on top at the taskbar's clock corner (WindowFromPoint respects
  the compositor's z-bands): the bar hides only when the taskbar itself is
  actually covered by a fullscreen surface — exactly the clock's behavior.
  Games and fullscreen video still hide it as before.
- **Bar icons render with smooth anti-aliased edges** instead of the old
  jagged "staircase" look. The chroma-keyed window can't show true
  semi-transparent pixels, so edge pixels used to be hard-thresholded to
  fully-on/fully-off; they are now pre-blended ("matted") onto the adaptive
  key colour — which is sampled from the real taskbar pixels behind the
  widget, so the blend matches what's actually there and no fringe appears.
- **Battery cell's value sat off the shared baseline** relative to the other
  metric cells — it now uses a single centered line (it only ever shows one
  number, unlike CPU/RAM/GPU's two-row layout) instead of a two-row layout
  with a permanently-empty top line.
- **Power cell's icon and value** were bottom-heavy against a too-wide gap;
  both are now vertically centered with the value pulled in closer to the
  icon.

### Investigated, not shipped
- **Universal CPU temperature** (AMD/Intel) — prototyped via the same
  LibreHardwareMonitor library, but the low-level MSR driver it needs is
  blocked by Windows Memory Integrity (VBS/HVCI) on a growing share of
  modern PCs — including ones where it's *required*, e.g. by some
  anti-cheat. Admin elevation doesn't help once VBS is on: the sensor reads
  back a hard 0 either way. A reliable version would need a separate
  elevated helper process; shelved for now given the uncertain payoff.
- **Bar staying visible above Start/Search/Notification Center** — two
  approaches tested live. (1) Confirmed (via Win32 `IsWindowVisible`, while
  Start was open) that the bar's own window stays alive, positioned, and
  topmost the whole time; the shell surfaces' compositor z-band simply sits
  above *all* ordinary topmost windows. (2) Reparenting the bar INTO
  Shell_TrayWnd (`SetParent`, the TrafficMonitor approach) — docking
  worked, but the moment Start opened this Windows build (11/26200)
  actively EVICTED the foreign child window, silently reparenting it back
  to the desktop with mangled styles. There is no supported way for a
  normal app to stay visible over the shell surfaces — the tray-icon live
  tooltip (above) is the workaround.

---

## [2.9.5] — 2026-07-10

Identical to 2.9.4 — version bump for a clean Microsoft Store resubmission
(the 2.9.4 submission was entangled with a stale, invalid package upload).

---

## [2.9.4] — 2026-07-10

### Fixed
- Scrolling right after switching Settings tabs no longer throws silent
  errors against the previous tab's destroyed canvas.

### Changed
- **Classic right-click menu tool is hidden in the Store (MSIX) build.** The
  MSIX container virtualizes HKCU registry writes into a private hive Explorer
  never reads, and Microsoft denied the `unvirtualizedResources` capability
  that would lift this (Store policy 10.6.3) — so inside the Store build the
  toggle cannot take effect and is not shown. The portable and installer
  builds keep the feature. It is also hidden on Windows 10, where the menu is
  already classic.
- `reg.exe` / `taskkill` / `tasklist` are now invoked via their full System32
  paths (hardening).
- The System tab's public-IP lookup is cached for 30 minutes.
- Privacy policy refreshed: stale weather section removed, the System tab's
  public-IP lookup (api.ipify.org) documented.
- MSIX: MaxVersionTested raised to 10.0.26200.

---

## [2.9.3] — 2026-07-02

### Added
- **GPU detail:** vendor, GPU processor (chip), colour depth, plus **live GPU
  usage %** and **VRAM in use** from the widget's own counters.
- **Network detail:** default **gateway**, **DNS servers** in use, and **public IP**.
- **CPU:** L2 cache size.
- **Battery detail:** health/wear % (design vs full-charge capacity), capacity
  (Wh), voltage and charge-cycle count (where the laptop exposes them).

### Fixed
- **RAM speed/type sometimes missing:** the big combined WMI scan could return
  Win32_PhysicalMemory empty under load. RAM now falls back to a small
  dedicated query, so speed (MHz) and type (DDR4/5) show reliably.
- **Classic right-click menu didn't always apply:** the Explorer restart was
  too quick and raced Windows' own auto-restart. It now waits for the shell to
  fully close and only relaunches it if Windows hasn't already.

---

## [2.9.2] — 2026-07-02

### Added
- **RAM detail:** memory type (DDR3/DDR4/DDR5) and the actual running speed
  (ConfiguredClockSpeed) now shown in both views.
- **Disk health** status (SMART "OK" → ✓ Healthy) per physical drive.
- **Battery status** line (Fully charged / Charging / On battery + time left),
  and the Battery section moved to the bottom of the Advanced view.
- **TPM** now detected without admin via the PnP device (shows on machines that
  have a TPM even when the privileged WMI class is unavailable).

### Fixed
- **Motherboard / RAM speed / model occasionally vanished** — WMI can return
  some classes empty under load. Motherboard, BIOS and system model now fall
  back to the registry (always available), and the WMI scan retries once and
  merges results so RAM speed and other sections no longer randomly disappear.

---

## [2.9.1] — 2026-07-02

### Added
- **System tab now has two views** — a **Summary** ("at a glance", Speccy-style)
  card with the key specs, and an **Advanced** view with the full per-component
  detail. A toggle at the top switches between them instantly (the scan is
  cached, so no re-query).
- **More system detail:** RAM **slots used + max supported capacity**, CPU
  **virtualization** state, GPU **driver date**, Windows **activation** status,
  **firmware mode** (UEFI/Legacy) and **domain/workgroup**.

### Changed
- **Superuser** is now a **category inside the Tools tab** (God Mode, Developer
  Mode, msconfig, Registry Editor, Group Policy, Services, Startup folder,
  System32) instead of a separate tab.
- New strings translated into all supported languages (EN, EL, ES, DE, FR, IT,
  PT, RU).

---

## [2.9.0] — 2026-07-02

### Added
- **Superuser tab** — one place for power-user shortcuts: **God Mode** (the
  hidden "All Tasks" shell view), **Developer Mode**, **System Configuration
  (msconfig)**, **Registry Editor**, **Group Policy**, **Services**, the
  **Startup folder** and the **System32 folder**.
- **Tools → Classic right-click menu** — one click toggles the Windows 10 style
  context menu on Windows 11 (per-user registry tweak, no admin) and restarts
  Explorer so it applies immediately.
- **System tab — much more detail:** machine make/model, device name & signed-in
  user, **battery** (charge, state, chemistry), **physical drives** (model, size,
  SSD/HDD, bus), **Windows install date**, and a **Security** section
  (Secure Boot + TPM).
- **General → "Hide when an app goes fullscreen"** is now a visible toggle
  (previously tray-menu only).

### Fixed
- **System tab was empty / partial on some machines** — the per-class WMI calls
  each spawned their own PowerShell (~5-7 s cold on slower laptops, ~70 s total)
  and timed out at 6 s. All classes are now fetched in a **single** PowerShell
  process (~10-12 s) with a generous timeout, and CPU/OS fall back to the
  registry/`platform` if WMI is unavailable, so those sections always populate.
- **BIOS date showed garbage** (`/Date(15…`) — the CIM date is now formatted to
  `yyyy-MM-dd` in PowerShell before it reaches Python.
- **Long System values were clipped** — field values now wrap instead of being
  cut off, and re-wrap when the window is resized.
- **Bar stayed on top of fullscreen video** — fullscreen detection no longer
  bails out on `IsZoomed` (Chrome reports fullscreen video as "zoomed"). It now
  distinguishes true fullscreen (fills the monitor exactly) from a maximized
  window (overhangs by the resize border), and works on any monitor / DPI.

### Changed
- **Settings window** no longer stays always-on-top — it surfaces on open then
  releases topmost, so other windows can come in front of it. Added a
  **minimize** button (it drops to the taskbar and restores with the frameless
  look intact).
- All new UI strings are translated into every supported language
  (EN, EL, ES, DE, FR, IT, PT, RU).

---

## [2.8.6] — 2026-06-30

### Fixed
- **Black strip flashing on the bar when values grew** — cells that changed
  width each tick (Network rate, Power watts) made the layered window resize,
  and Windows left the newly exposed strip un-keyed, so a black band flashed.
  The Network and Power cells now have a locked width (padded to their max), and
  the transparent colour key is re-asserted whenever the bar width changes — so
  battery (⚡ on plug-in), GPU and any other dynamic cell stay clean too.

---

## [2.8.5] — 2026-06-26

### Removed
- **Weather** and **earthquake alerts** have been removed entirely — the bar
  cells, the Alerts tab, the tray entries and their background threads are all
  gone. Existing configs are scrubbed so the features don't linger after update.
- The Tools tab **search box** and the weather **city input** were removed (the
  full tool list is always shown; weather is no longer present at all).
- The now-redundant "Always last" toggle in the Metrics tab.

### Fixed
- **Widget vanished behind a maximized window** — a maximized app (e.g. a
  maximized browser) was mistaken for a fullscreen game/video, so the
  hide-in-fullscreen logic withdrew the whole widget. Maximized windows
  (`IsZoomed`) are now excluded; the widget only hides for true fullscreen.
- **Dark halo around the bar numbers** — the adaptive chroma key now uses the
  most-common taskbar colour, keeping the readouts clean.
- **Customize window opened hidden behind the focused app** — it's now marked
  top-most so it always appears in front.
- No stray `tk`/`python` window in the taskbar.

---

## [2.8.4] — 2026-06-26

### Changed
- **Zero-lag polling** — all slow hardware reads are now handled by a dedicated
  background thread (`_SlowPoller`) so the main UI thread never blocks:
  - `nvidia-smi` (GPU watts) — was blocking the main thread up to 500 ms every 2 s
  - `psutil.sensors_battery()` — was called every tick; now pre-fetched every 1 s
  - `psutil.disk_io_counters(perdisk=True)` — moved off the main thread
  - `psutil.cpu_freq()` fallback — moved off the main thread
- `_is_fullscreen_foreground()` result is now cached for 250 ms so the Win32 API
  calls don't fire on every single tick.

---

## [2.8.3] — 2026-06-26

### Fixed
- **Weather city field and Tools search box could not be typed in** — the
  `focus_force()` call on the parent window was stealing keyboard focus back
  from the Entry widget immediately after the click. Focus is now forced
  directly on the Entry itself, deferred 10 ms so the click event settles first.

---

## [2.8.2] — 2026-06-25

### Added
- **Diagnostic self-test** — new 🩺 button in the System tab runs 18 read-only hardware probes (CPU, RAM, GPU, disk, battery, network, PDH counters, weather) and shows a pass / warn / fail report with a **Copy** button for sharing.
- **10 new Tools** (34 total):
  - ⚡ Reset GPU driver — recovers a frozen GPU via `Win+Ctrl+Shift+B`, no reboot needed
  - 🔄 Restart Explorer — unfreezes a stuck taskbar or desktop
  - 🛌 Hibernate — immediate hibernate
  - 🔐 Proxy settings · 🛡 VPN — open Windows Settings
  - 🔒 Lock screen — instant lock (Win+L)
  - 🔊 Sound devices — Sound Control Panel
  - 🎤 Microphone privacy · 📷 Camera privacy · 📋 Clipboard history
  - All actions are Store-safe (no admin) and translated across all 8 languages

### Fixed
- App now launches on unusual hardware — every startup hardware read (taskbar height, network counters, battery, VRAM, CPU frequency, CPU/GPU name) is individually guarded with a safe fallback
- Polling loop can no longer be silenced by a crash in a single tick
- Weather background loop now recovers cleanly from any exception
- Sound devices tool now opens correctly as a Control Panel applet

---

## [2.8.1] — 2026-06-25

### Fixed
- **Weather city/unit setting was missing** — after the tray menu was simplified, the weather submenu was never moved into the Customize window. It now lives under **Customize → Alerts → Weather** (°C/°F + city; leave empty for automatic location by IP)
- **Tab-switch crash** — switching from System to Tools before the hardware scan finished would paint System widgets into the Tools tab. The scan now discards its result if you've moved on
- Customize window is slightly taller so all rows fit without scrolling

---

## [2.8.0] — 2026-06-24

### Added
- **Live bottleneck analysis** — System tab shows the current limiting factor (CPU / GPU / RAM / VRAM / Disk) with severity colour, updated every second. Per-core check catches single-thread loads that hide behind a low average
- **Live uptime & boot time** in the System tab
- **Tools tab** — 24 shortcuts to built-in Windows tools across 5 categories, with a search box, List / Tiles layout toggle, and hover descriptions for every tool
- **DNS Boost** (Tools → Network) — benchmarks 15 resolvers over IPv4 + IPv6, ranks by latency, and shows your current DNS at the top for comparison. Applying is done through Windows' own network settings (Store-safe)
- **Icons or Text** — bar markers can show text labels (CPU / GPU / RAM …) instead of glyphs (Customize → Appearance)
- **Resizable Customize window**

### Changed
- New 3D glossy icon set for bar metrics and weather
- Removed vertical separators between metrics; tightened spacing
- VRAM total now read from the `GPU Adapter Memory\Dedicated Limit` PDH counter — correct on AMD RX 6000-series cards

### Fixed
- No more pale/white fringe around bar icons — binary-alpha threshold + 1 px erode keeps chroma-key edges clean
- Language and theme dropdowns no longer close the instant they open
- ASUS monitors no longer appear as "AUS"

---

## [2.7.1] — 2026-06-24

### Fixed
- Language and theme dropdowns dismissed themselves before the selection registered — `FocusOut` now waits 150 ms so the click lands first
- GPU VRAM reported half capacity on AMD RX 6000 series — now read from the PDH counter `GPU Adapter Memory(*)\Dedicated Limit` (same source as Task Manager)
- ASUS monitors with EDID code `AUS` (e.g. VG279QR, ProArt series) now show the correct brand name

---

## [2.7.0] — 2026-06-12

### Added
- **Customize window** — 6-tab settings dialog (General, Metrics, Appearance, Alerts, System, About) with live preview and drag-to-reorder metrics
- **System tab** — full hardware snapshot: CPU, RAM (per-module speed/vendor), GPU, motherboard + BIOS, monitors (EDID), audio, storage, network — each with a brand wordmark. Copy-all button for support tickets
- **Earthquake alerts** — EMSC + USGS feeds, felt-intensity model, configurable radius (default 100 km) and duration (default 20 min). Pulsing 🚨 dot on the bar with history popup
- **Power draw** — estimated CPU + GPU watts (NVIDIA via `nvidia-smi`; modelled from TDP otherwise)
- **Single-row detail mode** — choose between percentage or detail (GHz / GB / VRAM) on the single row
- **In-window donations** — PayPal & Revolut buttons in the About tab

### Changed
- **Rebrand to PulseDeck** — all user-visible surfaces updated; internal package identity unchanged so existing installs upgrade cleanly
- Localized Small / Normal / Large size labels; sharper Small font scale
- All new strings translated across 8 languages

### Fixed
- Black fringes around bar icons on light taskbars — icons are hard alpha-thresholded; chroma key adapts to the sampled taskbar colour
- Customize window no longer freezes while reordering metrics
- Throttled power, disk, and process sampling to keep the UI responsive

---

## [2.5.1] — 2026-06-10

### Fixed
- **Auto-start broken in Store builds** — inside the MSIX container the legacy `HKCU\…\Run` key is virtualised and ignored at logon. The app now detects MSIX via `GetCurrentPackageFullName` and registers via the startup task instead

### Changed
- `desktop:StartupTask` now defaults to `Enabled="true"` so first-time Store users get the standard Windows startup prompt
- Tray menu in MSIX mode shows **Startup…** → Windows Settings → Apps → Startup

---

## [2.5.0] — 2026-06-09

### Added
- **Auto-update check** — checks GitHub on launch (throttled to once every 12 hours); subtle "Update available" tray entry
- **Rich weather tooltip** — feels-like, humidity, wind speed, 3-day forecast with localized weekday names
- **Translated tooltips** — all hover panel strings translated across 8 languages

---

## [2.4.0] — 2026-06-09

### Added
- **Hover detail panels** — top processes (CPU & RAM), per-core load bars, VRAM used/total, network session totals, per-physical-disk I/O
- **Per-drive disk space** cells on the bar (C 62%, D 35%) — pick drives from the tray menu
- Used/total on the bar for GPU and RAM (e.g. `4.0 / 16`, `14 / 32`)

### Fixed
- Drive cells now correctly appear and disappear when toggled

---

## [2.3.0] — 2026-06-09

### Added
- **New branding** — new shield emblem across app icon, tray icon, and promo materials
- **On the taskbar** mode — widget sits inside the taskbar band next to app icons
- **Above the taskbar** mode — alternative strip just above the bar
- Self-healing auto-start — Run key is silently rewritten if the .exe is moved

### Fixed
- Widget no longer goes behind the taskbar when you click it

---

## [2.2.0] and earlier

Core feature set: live CPU, RAM, GPU, Network metrics on a transparent overlay; GPU VRAM via PDH; live CPU clock speed; weather via Open-Meteo; 10 themes; 8 languages; free dragging; system-tray settings; hide-in-fullscreen; single-instance lock.

---

**Microsoft Store:** <https://apps.microsoft.com/detail/9P128R4SVXLC>  
**Releases:** <https://github.com/FokionPapanikolaou/PulseDeck/releases>  
**Issues:** <https://github.com/FokionPapanikolaou/PulseDeck/issues>

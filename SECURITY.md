# Security Policy

## Supported versions
Only the latest release of PulseDeck (currently the **2.16.x** series) receives security
fixes. If you're on an older version, please update first via the
[Microsoft Store](https://apps.microsoft.com/detail/9P128R4SVXLC) or the
latest [GitHub release](https://github.com/FokionPapanikolaou/PulseDeck/releases/latest).

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

Instead, use GitHub's private reporting:

➡️ **[Report a vulnerability privately](https://github.com/FokionPapanikolaou/PulseDeck/security/advisories/new)**

I'll acknowledge within 72 hours and aim to ship a fix in the next release.
Coordinated disclosure is appreciated.

## What's in scope

PulseDeck is a small desktop utility — the realistic attack surface is:

- The optional weather widget making HTTPS calls to `ipapi.co`,
  `open-meteo.com` and `api.bigdatacloud.net` (reverse geocoding of the
  Windows Location fix, only to show your city's name)
- The optional auto-update check hitting `api.github.com` — it only reads
  the latest release tag and notifies you; nothing is downloaded or run
  automatically
- The connection monitor (on by default, can be switched off in
  *Settings → History → Connection*): a tiny ICMP ping to `1.1.1.1` every
  3 seconds (falling back to `8.8.8.8`, or a TCP connect to port 443 where
  ping is blocked) to measure packet loss and outages
- Features you start yourself: the public-IP display (`api.ipify.org`),
  the DNS benchmark (lookups to well-known public resolvers) and the speed
  test (`speed.cloudflare.com`)
- Reading Windows performance counters (PDH) and a few read-only registry
  keys
- The bundled third-party DLLs in `lhm/` (LibreHardwareMonitorLib, loaded
  via .NET interop for AMD/Intel GPU temperature; SHA256 hashes are in
  `lhm/SHA256SUMS.txt`)
- The cleanup / system tools: clearing `%TEMP%`, emptying the Recycle Bin,
  managing startup entries, Explorer context-menu registry entries and
  bulk file renaming — a bug here could delete or rename the wrong files,
  so reports about these are especially welcome
- The admin tools you start yourself (direct-download version only, hidden
  in the Microsoft Store build): applying a DNS resolver, creating a
  restore point and running an SFC + DISM scan — each asks for confirmation
  first, then one UAC prompt, and runs a fixed command with no user input;
  plus the port checker, which can close the app using a port after a
  confirmation (system processes and PulseDeck itself are protected)
- The settings file (`config.json`) and the other local data files
  (`history.csv`, `netusage.json`, `netquality.csv`, `outages.json`,
  `culprits.json`, `pulsedeck.log`)

If you find a way to make any of those misbehave (parsing crashes, traffic
redirection, privilege escalation, code execution from a crafted update
response, etc.), I'd like to hear about it.

## What's *not* in scope

- Microsoft Windows or the .NET runtime itself
- Third-party themes / hacks people apply on top of PulseDeck
- The Microsoft Store binary signing process (managed by Microsoft)

Thanks for helping keep PulseDeck safe! 🛡️

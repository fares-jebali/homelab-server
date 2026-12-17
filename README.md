# homelab

**English** · [Français](README.fr.md)

A recycled laptop turned into a small, always-on home server. It hosts my personal web app, a Matrix chat server with a messaging bridge, and a motion-detection camera. Each of these services runs in Docker with strict resource limits and is reachable **only through Tailscale**, with no port forwarding on the router. The host also runs [job-search-portal](https://github.com/idrissrb/job-search-portal), a public job board whose code lives in its own repository; it is the only service deliberately published on the Internet, through Tailscale Funnel (see [Measured state](#measured-state)).

This repository is a public showcase. It contains the sanitized configuration of the camera stack and of the host's reliability settings. Hostnames, network names, user names and secrets are replaced with generic examples.

## The machine

| | |
|---|---|
| Hardware | recycled laptop: Intel Core i5-7200U (2 cores / 4 threads), **4 GB RAM**, 500 GB disk |
| OS | Ubuntu Server 26.04 LTS, headless (lid closed or open, screen backlight off) |
| Runtime | Docker 29 + Compose, one Compose project per service group |
| Network | Tailscale (WireGuard mesh) + `tailscale serve` for HTTPS |
| Load (snapshot below) | load average 0.08 / 0.20 / 0.16, 1141 MiB RAM used out of 3275 MiB |

## Services

| Service | What it does | Stack |
|---|---|---|
| **Personal web app** | Study planner PWA that aggregates several sources into one schedule ([source code](https://github.com/fares-jebali/tandhim)) | Next.js, SQLite, background worker |
| **Matrix server** | Self-hosted chat homeserver, plus a bridge to a messaging service | tuwunel (Rust Matrix homeserver), mautrix bridge |
| **Motion-detection camera** | Live view, motion alerts as push notifications, short clips with audio | motionEye, custom Python PWA, ffmpeg |

### Architecture

```mermaid
flowchart LR
  phone["📱 Phone / laptop<br/>(Tailscale client)"]
  subgraph ts["Tailscale tailnet (private, WireGuard)"]
    direction LR
    serve["tailscale serve<br/>HTTPS, tailnet-only"]
  end
  phone -- "https://server.tailnet-name.ts.net" --> serve

  subgraph host["Ubuntu Server laptop (4 GB RAM)"]
    direction TB
    subgraph app["Web app project"]
      web["web :3000"]
      worker["worker<br/>(jobs, daily DB backup)"]
      db[("SQLite")]
      web --- db
      worker --- db
    end
    subgraph chat["Matrix project"]
      matrix["Matrix homeserver :8008"]
      bridge["messaging bridge"]
      bridge --- matrix
    end
    subgraph cam["Camera project"]
      motioneye["motionEye / motion<br/>(webcam, detection)"]
      control["control<br/>(PWA, arm/disarm, Web Push)"]
      audio["audio<br/>(mic → RAM buffer)"]
      janitor["janitor<br/>(7 days / 10 GB)"]
      media[("clips + photos")]
      cwd["watchdog.sh<br/>(user cron, every 5 min)"]
      cwd -. "API probe + cgroup<br/>pids / memory" .-> motioneye
      cwd -. "docker compose restart" .-> motioneye
      motioneye --> media
      audio -. "audio track" .-> media
      motioneye -- "motion event" --> control
      janitor --> media
      control --- media
    end
    wd["hardware watchdog<br/>+ kernel panic reboot"]
  end

  serve -- ":443" --> web
  serve -- ":8448" --> matrix
  serve -- ":8445" --> control
  serve -- ":8443" --> motioneye
  control -- "encrypted Web Push" --> push["Apple / browser<br/>push service"]
  push --> phone
```

All published container ports are bound to `127.0.0.1`. The services in this repository are reached only through `tailscale serve` (tailnet-only), which terminates HTTPS with a valid certificate for the machine's tailnet name and forwards to localhost.

## Private access with Tailscale (why no port forwarding)

- **No Internet attack surface for these services.** None of them listens on the public IP, so there is nothing to scan, brute-force or exploit. Only devices signed in to my tailnet can even open a TCP connection to them.
- **Host firewall as a second layer.** ufw denies all inbound traffic by default. Its only allow rule is SSH (22/tcp) on the `tailscale0` interface, for IPv4 and IPv6, so SSH can't be reached from the LAN or the Internet either, even though the host has public IPv6 addresses (`sudo ufw status verbose`, 2026-12-10).
- **Works behind any network.** Home connections are often behind CGNAT or a router I can't configure. Tailscale traverses NAT, so there is no router configuration and no dynamic DNS to maintain.
- **Real HTTPS without exposing anything.** `tailscale serve` provides certificates for `*.ts.net` names, which mobile browsers and PWAs need (service workers, push notifications).
- **Identity-based access.** Access follows my Tailscale devices, and every app still has its own login on top.

Trade-off: a device must have Tailscale running to open the apps. Push notifications are the exception: they go through the platform's push service and arrive without it. They carry only an end-to-end encrypted payload.

## Resource limits

Everything shares 4 GB of RAM, so every container has a hard memory cap (`mem_limit` = `memswap_limit`: no swapping past the limit). The camera, the most CPU-hungry and least important service, also gets CPU caps and a low `cpu_shares` weight, so the web app always wins under contention.

| Service | Memory limit | CPU limit | Measured RAM (snapshot) |
|---|---|---|---|
| web app – web | 512 MB | – | 98.5 MiB |
| web app – worker | 384 MB | – | 167.2 MiB |
| Matrix homeserver | 512 MB | – | 184.9 MiB |
| messaging bridge | 384 MB | – | 72.4 MiB |
| camera – motionEye | 400 MB | 1.0 CPU, low weight | 267.2 MiB (6.24 % CPU) |
| camera – control (PWA) | 96 MB | 0.25 CPU | 44.3 MiB |
| camera – audio | 64 MB | 0.25 CPU | 32.0 MiB |
| camera – janitor | 32 MB | 0.1 CPU | 0.8 MiB |

Container logs of the web app and camera are capped too (`json-file`, 5–10 MB × 2–3 files).

## Measured state

One snapshot, taken on 2026-12-10 at 13:23 UTC, about two hours after a host reboot. Every number in this README's tables comes from these read-only commands on the server:

| What | Value | Command |
|---|---|---|
| Host up since | 2026-12-10 11:29 UTC | `uptime -s` |
| Load average (1 / 5 / 15 min) | 0.08 / 0.20 / 0.16 | `uptime` |
| RAM | 1141 MiB used, 2133 MiB available, out of 3275 MiB; swap unused | `free -m` |
| Containers running | 11: the 8 in the table below, plus 3 for [job-search-portal](https://github.com/idrissrb/job-search-portal), documented in its own repository (its Tailscale sidecar is published through Funnel, on purpose) | `docker ps`, `tailscale funnel status` |
| Per-container RAM and CPU | see [Resource limits](#resource-limits) | `docker stats --no-stream` |
| Camera containers | 4 running, `RestartCount` 0, motionEye `healthy` | `docker inspect` |
| Camera recordings | 75 clips, 656 MB (7-day / 10 GB retention) | `find media -name '*.mp4' \| wc -l`, `du -sh media` |
| Watchdog interventions | 2 restarts (PID counter at 150/200 on 2026-11-28, 151/200 on 2026-12-04) and 1 restart deferred because a clip was being written | `grep` in `watchdog.log` (first entry 2026-11-28) |

Both restarts were preventive: the PID counter reached the 75 % threshold about six days apart, before the 200 limit that caused the original outage. No restart was triggered by an unresponsive API or by memory.

The watchdog logs its actions, not availability, so there is **no uptime percentage yet**. Measuring it (probe results written to a time series) is on the to-do list.

## Reliability

- **Never sleeps.** Sleep and hibernate targets are masked, and closing the lid is ignored ([`lid-ignore.conf`](host/etc/systemd/logind.conf.d/lid-ignore.conf)). The screen backlight is switched off at boot by a small systemd unit ([`backlight-off.service`](host/etc/systemd/system/backlight-off.service)).
- **Hardware watchdog.** The chipset's Intel TCO watchdog is loaded explicitly, because Ubuntu blacklists watchdog drivers by default ([`watchdog.conf`](host/etc/modules-load.d/watchdog.conf)). systemd pets it every few seconds; if the system freezes for 30 s, the hardware resets the machine ([`system.conf.d/watchdog.conf`](host/etc/systemd/system.conf.d/watchdog.conf)).
- **Reboot after a kernel crash.** Panics, oopses, soft and hard lockups trigger an automatic reboot after 10 s ([`90-anti-hang.conf`](host/etc/sysctl.d/90-anti-hang.conf)).
- **Application-level watchdog for the camera.** A cron job ([`watchdog.sh`](camera/scripts/watchdog.sh), no root) checks every 5 minutes that motion's API answers and reads the container's cgroup counters. It restarts the container if the API is down twice in a row, or as a precaution when the PID counter passes 75 % of `pids_limit` or motion's memory passes 85 % of `mem_limit`. Precautionary restarts wait until no clip is being written. A container stopped on purpose is never restarted.
- **Everything comes back on its own.** All containers use `restart: unless-stopped`, and the main ones have health checks. `tailscale serve` is persistent, and the camera's armed/disarmed state is stored on disk. A full reboot was tested: every service came back without intervention.
- **Power cuts.** The laptop battery acts as a small built-in UPS for short outages. After a complete power loss the machine has to be switched on by hand, because it has no "power on after AC loss" setting configured.
- **Verified backups (web app).** The worker takes a hot SQLite backup every night (backup API, WAL-safe), keeps 14 days, and **verifies each backup** with an integrity check right after writing it. A script copies the backups off the server to another machine. The restore script first runs a dry run that checks the backup and compares it with the live database, and only replaces the database when explicitly confirmed. It keeps a copy of the current database first.
- **Not backed up (by design or yet).** Camera recordings are disposable (7 days, 10 GB cap). The Matrix server's data isn't backed up yet; it's next on the list.

## The camera stack

Files: [`camera/`](camera/), host settings: [`host/etc/`](host/etc/).

- **motionEye 0.44** (the `motion` daemon) captures 720p MJPEG at 4 fps from the built-in webcam.
  - Detection triggers when 0.4 % of the frame changes for 2 consecutive frames, with automatic noise tuning, despeckle and a light-switch filter.
  - Recording is continuous for the whole event (10 s post-capture), so clips follow real time.
  - The configuration is generated by calling motionEye's own Python API ([`configure_camera.py`](camera/setup/configure_camera.py)) instead of hand-writing its config files.
- **control** ([`app.py`](camera/control/app.py)) is a small Python server (standard library + `cryptography`) behind a PWA installed on the phone's home screen. It provides:
  - live view (MJPEG proxy), snapshot, and an arm/disarm switch that pauses motion detection through motion's web-control API;
  - a list of events, playable with HTTP `Range` support (needed for video on iOS), and multi-select delete;
  - login with a signed session cookie, CSRF checks and path-traversal protection;
  - **Web Push implemented from the RFCs** (RFC 8291 message encryption, RFC 8292 VAPID), so no third-party notification service is needed and the push provider only sees ciphertext.
- **audio** ([`audio.sh`](camera/scripts/audio.sh)) records the microphone with ffmpeg into 5-second AAC segments in a RAM-only tmpfs buffer (15 min). When a clip ends, [`addaudio.sh`](camera/scripts/addaudio.sh) muxes the matching audio into the MP4 without re-encoding the video. The microphone is off whenever the camera is disarmed.
- **janitor** ([`janitor.sh`](camera/scripts/janitor.sh)) enforces 7-day retention and a 10 GB cap, oldest first.
- **watchdog** ([`watchdog.sh`](camera/scripts/watchdog.sh)), run from the user's crontab, restarts motionEye when motion stops answering or its PID or memory counters get close to their limits.

Setup: `bash camera/bootstrap.sh` (no root: secrets, image build, camera config), then `sudo bash camera/root-setup.sh` (backlight, `tailscale serve`, watchdog). Secrets live in `.env` (mode 600, git-ignored); see [`.env.example`](camera/.env.example).

## Planned: serving a fine-tuned model

Status: **design only, nothing deployed yet.** No latency or throughput figure is given until it is measured on this machine.

**Choice: llama.cpp (`llama-server`), not vLLM, on this host.** The host has no discrete GPU, only Intel HD Graphics 620 (`lspci`), and no `/dev/nvidia*`. The CPU supports AVX2 and FMA (`/proc/cpuinfo`), which llama.cpp's CPU kernels use. vLLM's strengths (PagedAttention, continuous batching for many concurrent users) pay off on a GPU, so it only makes sense if a GPU machine joins the tailnet later. Both expose an OpenAI-compatible API, so clients won't change if the backend does.

**Where it fits.** It follows the same pattern as the other services:

- its own Compose project `llm`, so it can be stopped or rolled back without touching the web app, Matrix or the camera;
- port bound to `127.0.0.1`, published on the tailnet only by a new `tailscale serve` port (the four existing ones stay as they are);
- hard `mem_limit` = `memswap_limit`, sized below the 2133 MiB measured as available (see [Measured state](#measured-state)), which in practice means a small model in a 4-bit GGUF quantization; `cpus` cap and the lowest `cpu_shares`, so the web app keeps priority;
- health check on `/health`, Prometheus metrics from `llama-server --metrics`, and the same kind of cron watchdog as the camera;
- the model file mounted read-only, one versioned file per release.

```mermaid
flowchart LR
  subgraph train["Training (off this host, GPU)"]
    ft["fine-tune (LoRA)"] --> merge["merge adapter"] --> gguf["convert to GGUF<br/>+ quantize"]
    gguf --> eval["offline eval<br/>(fixed prompt set)"]
  end
  eval -- "versioned artifact<br/>+ sha256" --> models

  subgraph host["Ubuntu Server laptop"]
    direction TB
    subgraph llm["llm project (planned)"]
      models[("models/<br/>model-vN.gguf, read-only")]
      server["llama-server<br/>OpenAI-compatible API<br/>/health · /metrics"]
      models --> server
    end
    wd2["watchdog.sh<br/>(cron)"] -. "probe /health,<br/>restart" .-> server
    smoke["smoke test<br/>(after each deploy)"] -. "fixed prompts" .-> server
  end

  serve["tailscale serve<br/>new tailnet-only port"] --> server
  clients["tailnet clients<br/>(web app, scripts, phone)"] --> serve
```

**Release flow.** Train and evaluate off-host → copy a new versioned GGUF with its checksum → point the Compose file at it → `docker compose up -d` → smoke test with fixed prompts → roll back to the previous file if it fails.

## What I learned

- **Shared network namespaces are fragile.** I first ran the PWA with `network_mode: service:motioneye` to reach motion's localhost API. Restarting motionEye silently left the PWA without a network. I moved it to the normal Compose network and made motion's API listen on the internal network only, never published.
- **Read the tool's defaults.** motionEye only writes some motion options with `setdefault`, so changing its main config didn't change motion's behaviour until I forced the value. Lesson: always verify the effective configuration, not the one you wrote.
- **Motion detection compresses time.** By default motion only writes frames that contain motion, so a 20-second event became a 4-second clip and the audio drifted. Recording the full event (post-capture = event gap) made clips real-time and the audio sync trivial.
- **Thresholds depend on geometry.** A person far away covers about 1 % of the frame. A 2 % threshold only fired when someone came close, so I tuned it from what the camera actually sees.
- **PID 1 ignores signals.** A shell script as a container's main process ignored `SIGTERM`, so `docker stop` waited for the kill timeout. An explicit `trap` and `sleep & wait` fixed it.
- **iOS PWAs have their own rules.** Push only works once the app is installed to the home screen. HTTP Basic auth is unreliable in standalone mode, so I used a cookie login. Safari doesn't refire `onload` on a reused MJPEG `<img>`, and video needs `Range` requests.
- **Strict CPU limits change performance assumptions.** Drawing PWA icons pixel by pixel at startup took minutes under a 0.1-CPU cap. Generating them lazily and caching them on disk fixed it.
- **A healthy container can still be dead inside.** After three days, the camera app reported "camera unreachable" while Docker showed motionEye as *healthy*. Inside, nothing could start: "Cannot fork". The cgroup counted 200 PIDs (the limit) while only about 10 threads existed. Exited tasks stayed charged, at roughly 35 a day. The health check only tested motionEye's web UI, not the motion daemon, and Docker never restarts an *unhealthy* container on its own anyway. The fix is a host-side watchdog that checks the part that matters and watches the counters before they hit the limit.
- **Ubuntu blacklists watchdog drivers.** The hardware watchdog was there all along, but it had to be loaded explicitly.
- **`set -euo pipefail` cuts both ways.** `systemctl is-enabled` returns non-zero for masked units, which aborted my setup script halfway. Every pipeline that may legitimately "fail" needs `|| true`.
- **Keep secrets and personal data out of git from day one.** `.env` files, a `.gitignore` written before the first commit, and a scan (gitleaks plus custom patterns) before anything is published.

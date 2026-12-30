<p align="center">
  <img src="docs/logo.svg?v=2" alt="LLM Control Center Logo" width="88">
</p>

<h1 align="center">LLM Control Center (<code>llm-cc</code>)</h1>

<p align="center">
  A lightweight <strong>GTK3 Desktop &amp; Headless Web Control Center</strong> for running local <code>llama.cpp</code> models and optional companion AI services.<br/>
  <em>Built in collaborative pair-programming with Gemini as AI co-developer and sparring partner.</em>
</p>

![LLM Control Center Main Window](docs/screenshot.png)

## Why LLM Control Center?

Running local LLMs with `llama.cpp` gives you full privacy, zero subscription costs, and complete control over quantization and context sizes—but managing CLI flags, switching between models, tracking unified memory/VRAM limits, and starting companion services (WebUI, speech-to-text, text-to-speech, private web search) quickly becomes tedious in multiple terminal windows.

**LLM Control Center (`llm-cc`)** brings everything into one clean, responsive interface without heavy Electron overhead:

* **Native GTK3 Desktop App (`llm-cc`):** Lightweight Linux desktop interface with native theme integration, live log tabs, and an optional desktop system tray applet.
* **Zero-Dependency Headless Web UI (`llm-cc --web` / `llm-web`):** Browser-based control center built purely on Python's standard library for servers, Proxmox LXCs, Docker containers, macOS, Windows WSL, or remote access.

---

## Quick Start

1. **Install `llama.cpp`:** Make sure `llama-server` is installed and available in your `PATH` (or set its full path in `config.toml`).
2. **Install `llm-cc`:**
   * **Pre-built packages ([GitHub Releases](https://github.com/gh-wsits/llm-cc/releases)):** Download the `.deb` (Debian/Ubuntu/Mint), `.rpm` (Fedora/RHEL/openSUSE), portable `.AppImage` (any distro), `PKGBUILD` (Arch Linux), or `llm-cc.nix` (Nix / NixOS):
     ```bash
     # Debian / Ubuntu / Linux Mint
     sudo apt install ./llm-cc_*_all.deb

     # Fedora / openSUSE / RHEL
     sudo dnf install ./llm-cc-*-1.noarch.rpm

     # Universal AppImage (any x86_64 Linux distro)
     chmod +x ./LLM_Control_Center-*-x86_64.AppImage
     ./LLM_Control_Center-*-x86_64.AppImage

     # Arch Linux (with downloaded PKGBUILD)
     makepkg -si

     # Nix / NixOS (Flake directly from GitHub, or with downloaded llm-cc.nix)
     nix run github:gh-wsits/llm-cc
     ```
   * **Or install from source (Linux Desktop, Headless Servers, macOS & WSL2):**
     ```bash
     git clone https://github.com/gh-wsits/llm-cc.git
     cd llm-cc
     ./install.sh   # or ./install.sh --dev for symlinks
     ```
     > **Headless Linux, macOS, and Windows (WSL2):** The Web UI (`llm-cc --web`) uses only the Python 3.11+ standard library—no GTK3, PyGObject, or X11/Wayland dependencies are required.
3. **Launch the app:** Ensure `~/.local/bin` is in your `PATH`, then open **LLM Control Center** from your application menu or run:
   ```bash
   llm-cc          # Desktop GTK3 Control Center
   llm-cc --web    # Headless Web Control Center (alias: llm-web) -> http://127.0.0.1:8099
   ```
4. **Download & start your first model:**
   * Click **Download Model**, enter a Hugging Face repository ID (e.g. `bartowski/Qwen2.5-Coder-32B-Instruct-GGUF`), click **Fetch Files**, select a `.gguf` file, and click **Download & Create Config**.
   * Select the new model in the list and click **Start Model**. Your OpenAI-compatible API is now live at `http://localhost:8080`.

---

## Platform & Hardware Compatibility

`llm-cc` is primarily developed and tested on **Linux (`x86_64`)** desktop systems—specifically on **AMD Unified Memory (UMA / Strix Halo)** hardware. Because the codebase is written in pure Python 3.11+ without compiled native extensions, the headless Web UI (`llm-cc --web`) is designed to run across a wide range of platforms, though several environments have not yet been verified on physical hardware:

| Platform / Hardware | Status | Notes |
| :--- | :--- | :--- |
| **Linux (`x86_64`) — Desktop (GTK3 & Web UI)** | **Tested (Primary)** | Verified on Wayland & X11 desktop environments; full support for AMD UMA/GTT memory & VRAM accounting. |
| **Linux (`x86_64`) — NVIDIA & Intel GPUs** | **Implemented / Untested** | Dedicated VRAM telemetry via `nvidia-smi` (NVIDIA) and DRM sysfs (Intel) is implemented, but not yet verified on physical hardware. |
| **Linux (`x86_64`) — Headless Servers & Proxmox LXC/VM** | **Designed / Test Pending** | `llm-cc --web` requires only Python 3.11+ (no GTK3/X11) and supports `systemd --user` + `loginctl enable-linger` or `cron @reboot`. *(Proxmox verification coming soon.)* |
| **Linux (`aarch64` / ARM64)** | **Designed / Untested** | Pure Python runtime works on ARM64; pre-built `.deb` / `.rpm` / Nix packages are architecture-independent (`noarch` / `all`), while the `.AppImage` currently targets `x86_64`. |
| **macOS (Apple Silicon & Intel)** | **Designed / Untested** | `llm-cc --web` runs with Python 3.11+ and includes `launchd` user-agent autostart support; hardware memory telemetry currently falls back gracefully on non-Linux hosts. |
| **Windows (WSL2)** | **Designed / Untested** | Supported inside a WSL2 Linux distribution using `llm-cc --web` (and `systemd` or `cron @reboot` inside WSL2). |

> **Hardware & Platform Reports Welcome:** Because we do not have physical access to every GPU vendor, ARM64 board, or macOS/WSL2 setup, **test reports, bug reports with logs from `~/.local/state/llm-cc/`, and pull requests** from other architectures are greatly appreciated!

---

## Documentation

For deeper technical details, configuration references, and diagnostics, see the guides in [`docs/`](docs/):

* **[Visual GUI Tour (Desktop & Web Screenshots)](docs/gui-tour.md)** — Side-by-side walkthrough of the GTK3 desktop window and the headless Web UI (`llm-cc --web`), GGUF downloader, service installer, and custom frontend presets.
* **[System Architecture & Process Lifecycle](docs/architecture.md)** — Component overview, `~/.local/state/llm-cc/` coordination, process groups, AMD UMA/GTT memory accounting, and Open WebUI zero-config auto-wiring.
* **[Configuration Reference (`config.toml` & `model.conf`)](docs/configuration.md)** — Complete reference for `[general]`, `[llama]`, `[services.<function>.<technology>]`, multilingual Piper voice mapping, and per-model parameters.
* **[Companion Services, Installer & Uninstaller](docs/services-and-installer.md)** — `uv` vs. `venv` environments, OpenAI-compatible STT/TTS proxies (`whisper-run` & `tts-run`), SearXNG setup, and external binary safeguards.
* **[Troubleshooting & Diagnostics](docs/troubleshooting.md)** — Parallel Ollama conflicts, Open WebUI persistence overrides, voice-call vs. chat language context, web search behavior, and KV-cache tuning.

---

## User Guide

### 1. Models & Built-in Hugging Face Downloader

* **Model Table:** Displays all model folders found in `models_dir` (default: `~/ai/models/llm-cc`), including their custom description, total file size on disk, configured context length, Vision support (`Yes` if an `*mmproj*.gguf` projector is present), and active runtime status.
* **Download Model:** Opens the integrated Hugging Face GGUF browser.
  * Sort files by **Select**, **GGUF File**, or numeric **Size** by clicking the column headers.
  * Selecting a split GGUF (e.g. `...-00001-of-00003.gguf`) automatically selects all matching parts; you can also add an `mmproj` Vision projector or uncheck individual parts to resume/reload specific files.
  * Automatically suggests a clean folder name and description and creates a ready-to-use `model.conf` once the download finishes.
* **Delete Model:** Safely removes the selected model folder after a confirmation prompt showing the exact path and freed disk space (blocked while that model is actively running).

### 2. Per-Model Configuration (`model.conf`)

Each model folder stores its own shell-compatible `model.conf` file. Selecting any model loads its parameters into the form; clicking **Save Config** writes them back immediately:

| Field | `model.conf` Key | Description |
| :--- | :--- | :--- |
| **Description** | `DESCRIPTION` | Friendly label shown in the model table (e.g. `32B Dense + Vision`). |
| **Context** | `CTX_SIZE` | Context window size in tokens (`-c`). Larger values increase KV-cache memory usage. |
| **Cache Reuse** | `CACHE_REUSE` | Minimum chunk size for prompt cache reuse (`--cache-reuse`, `0` disables). |
| **Temp** | `TEMP` | Sampling temperature (`--temp`). Lower (`0.1–0.3`) is more deterministic; higher (`0.7–1.0`) is more creative. |
| **Top-P / Top-K / Min-P** | `TOP_P`, `TOP_K`, `MIN_P` | Token sampling thresholds passed directly to `llama-server`. |
| **Extra Args** | `EXTRA_ARGS` | Additional model-specific `llama-server` flags (e.g. `--reasoning-budget 0` or `--image-max-tokens 2048`). |

### 3. Server Control & Segmented Memory Bar

* **Start Router (Multi-Model Router Mode):** Launches `llama-server --models-preset` (`llm-router`), dynamically generating a preset file for all models in `models_dir` so clients like Open WebUI can switch models on the fly.
* **Start Model (Single-Model Mode):** Launches `llama-server` (`llm-run`) with the exact parameters of the selected model and its Vision projector (if present).
* **Stop `<Model>` / Stop Router:** Cleanly terminates the running `llama-server` process group.
* **Segmented Memory & Swap Bar:**
  * **RAM (Blue):** Active operating system & application memory.
  * **VRAM / VRAM+GTT (Purple):** GPU memory usage (read via DRM sysfs for AMD/Intel or `nvidia-smi` for NVIDIA). On discrete and multi-GPU setups, total VRAM across all detected GPUs is shown in its own dedicated right-hand bar segment; on AMD Unified Memory (UMA / Strix Halo) systems, dynamic GTT allocations are separated from System RAM so memory is never counted twice.
  * **Free (Light Grey):** Remaining fast physical memory available before the kernel starts swapping.
  * **Reserve (Dark Grey):** Hardware/OS-reserved RAM (`MemTotal - GTT limit`) kept aside so your desktop stays responsive.
  * **Swap (Orange/Red):** Appears dynamically in the bar as soon as active swap is used—serving as an early visual warning before an Out-Of-Memory (OOM) kill occurs.
* **Model & KV Context Bar (Single & Multi-Model Router Telemetry):** Displays each loaded model's VRAM breakdown (**Model Weights**, **Active KV Context Tokens**, and **Pre-allocated Free KV Cache**). When multiple models are loaded simultaneously in Router Mode (`router_models_max > 1`, e.g. for agent workflows), each loaded model gets its own stacked bar and live token counter.

### 4. Companion Services & Live Logs

In the lower section of the left control panel, you can install, start, stop, or uninstall local companion AI services independently—each with a live TCP/process status dot (stopped, starting, ready, or error) and port tooltip:

* **Open WebUI (default port `3000`):** Web-based chat interface automatically wired to `llama-server` and active companion services. Provides a **Launch** button next to its switch once the port is reachable.
* **Whisper Speech-to-Text (`whisper-run`, default port `8081`):** OpenAI-compatible `/v1/audio/transcriptions` proxy around `whisper-server` (or an auto-installed `faster-whisper` wrapper).
* **Piper Text-to-Speech (`tts-run`, default port `8082`):** Local FastAPI OpenAI-compatible `/v1/audio/speech` server powered by Piper ONNX voices, using `lingua-language-detector` to switch voices sentence-by-sentence when responses mix languages.
* **SearXNG Search (`websearch-run`, default port `8888`):** Self-hosted meta-search engine for privacy-preserving web search / RAG in Open WebUI.
* **Custom Services & Presets (`[services.custom.<id>]`):** Add pre-configured templates for **ComfyUI**, **Automatic1111 WebUI**, **InvokeAI**, **LiteLLM Proxy**, or **MCP OpenAPI Proxy** (or any custom command) via **⚙ Settings → Options… → Custom Services → Add Preset…**—complete with **Launch** URL buttons, log tabs, and `llm-tray` integration.
* **In-App Installer & Uninstaller (GTK3 & Web UI):** Uninstalled built-in services show an **Install** button for one-click `uv`/`venv` setup; installed services show a trash icon next to their switch for clean removal with an exact path preview.
* **Right Panel — Live Logs & Settings Toolbar:**
  * Each active component writes to its own tab (`llama-server`, `Open WebUI`, `Whisper Speech-to-Text`, `Piper Text-to-Speech`, `SearXNG Search`, and `custom_<id>`), read incrementally by byte offset with auto-follow and **Jump to Bottom**.
  * The toolbar above the log tabs provides **Tray Icon**, **Clear Log**, **Jump to Bottom**, **Hide/Show Logs**, and the **⚙ Settings** menu (**Options…**, **Reload Config & Models**, **Edit config.toml…**).

### 5. System Tray Applet (`llm-tray`, GTK3 Desktop) & Quit Safeguards

* Enable **Tray Icon** above the log tabs to launch `llm-tray` in your desktop panel.
* Left-clicking the tray icon focuses the existing **LLM Control Center** window (single-instance); right-clicking lets you toggle Router Mode or individual companion services without opening the main window.
* **Quit Protection & Automatic Re-Attach:** Closing the last active monitor (either the main window when the tray is off, or quitting the tray when the window is closed) while `llama-server` or companion services are still running prompts you to **Stop All & Quit**, **Keep Running & Quit**, or **Cancel**. When you reopen `llm-cc`, `llm-tray`, or `llm-web` later, all running processes and logs are automatically re-adopted via `~/.local/state/llm-cc/` so the UI always reflects live state.

### 6. Headless Web Control Center (`llm-cc --web`)

![LLM Control Center Web UI](docs/screenshot-web.png)

* **Zero Extra Dependencies:** Built purely on Python's standard library (`ThreadingHTTPServer`) and a self-contained web UI (`ui/llm-web.html`)—runs on headless Linux servers, Proxmox LXCs, Docker containers, macOS, Windows WSL, or remote browsers without GTK3 or X11/Wayland.
* **Full Feature Parity & Shared State:** Coordinates directly with `llm-cc` and `llm-tray` via `~/.local/state/llm-cc/`, exposing the exact same memory/VRAM bars, model controls, `model.conf` editor, Hugging Face GGUF downloader (sortable table, split-shard grouping, VRAM/RAM fit check, HF token status), interactive companion service installer/uninstaller (`uv`/`venv`, Whisper models, Piper voices, exact removal previews), Options dialog with live parameter help & validation, and incremental live logs.
* **LAN Binding & Token Auth (`[web]`):** Configure `host = "0.0.0.0"`, `port = 8099`, and `token = "<secret>"` in `config.toml` (or pass `--host`, `--port`, `--token` on the CLI, or click **Generate & Enable Token** directly in the web banner).
* **Themes & Custom Palette Editor:** While the GTK3 desktop app automatically follows your desktop's system GTK theme (light or dark), `llm-cc --web` lets you switch between **System (Auto)**, 11 built-in light and dark presets (*Catppuccin*, *Cool Grey Light*, *Dark*, *Dracula*, *Gruvbox*, *Light*, *Nord*, *Solarized*, *Tokyo Night*), or a custom `[web.custom_theme]` palette under **Options → Web UI Theme**.
* **User-Space Background Service & Boot Autostart:** Under **Options → Web UI** (GTK3) or **Options → Web UI & Auth** (Web UI), install `llm-cc --web` as a user-space background service (`systemd --user`, `cron @reboot`, `launchd`, or XDG fallback—no `sudo`/root required) and optionally enable `loginctl enable-linger` so the Web UI starts on system boot before login while leaving running AI backends untouched.

---

## Configuration (`~/.config/llm-cc/config.toml`)

On first launch, `config/config.example.toml` is copied to `~/.config/llm-cc/config.toml`. You can customize paths, ports, default sampling values, and global `llama-server` flags (such as `-fa on -ngl 99`).

If you do not use one of the companion services, simply set `enabled = false` in its section—its switch and log tab will remain visible in a disabled state without cluttering your workflow:

```toml
[services.search.searxng]
enabled = false
```

You can also register custom local services under `[services.custom.<id>]`:

```toml
[services.custom.my_service]
enabled = true
label = "My Local Service"
port = 8090
command = "~/ai/my-service/run.sh --port 8090"
```

---


## Command-Line Tools Overview

All components are modular and can also be invoked directly from the terminal or scripts:

| Command | Purpose |
| :--- | :--- |
| `llm-cc` | Launches the main GTK3 Control Center window (single-instance). |
| `llm-web` | Convenience alias for `llm-cc --web` (launches the headless Web Control Center without GTK3/X11 dependencies). |
| `llm-tray` | Launches the GTK3 desktop system tray applet synchronized via `~/.local/state/llm-cc`. |
| `llm-run <model-name>` | Starts `llama-server` for a single model directory using its `model.conf`. |
| `llm-router` | Generates a `--models-preset` INI file for all models and starts `llama-server` in router mode. |
| `tts-run` | Starts the multi-language Piper TTS FastAPI server. |
| `whisper-run` | Starts `whisper-server` with your configured Whisper GGML model. |
| `websearch-run` | Starts the local SearXNG instance (auto-provisioning `settings.yml` if needed). |

---

## Troubleshooting & FAQ

> [!IMPORTANT]
> `llm-cc` is a launcher and wrapper—for application bugs, model behavior, or tool-specific CLI flags/parameters, please consult the respective upstream projects (see [Troubleshooting & Diagnostics](docs/troubleshooting.md)).

<details>
<summary><strong>Why is VRAM usage higher than the .gguf file size on disk?</strong></summary>

The `.gguf` file size only reflects the compressed model weights. At runtime, `llama-server` also allocates the **KV cache** for your configured `CTX_SIZE`, compute scratch buffers, and (for Vision models) the `mmproj` image encoder. Tip: adding `-ctk q8_0 -ctv q8_0` to `EXTRA_ARGS` (or `global_extra_args`) cuts KV-cache memory roughly in half with minimal quality impact.
</details>
<details>
<summary><strong>What happens if I load a model that exceeds my free physical RAM/VRAM?</strong></summary>

On Linux systems with Unified Memory (such as AMD Strix Halo), the kernel will start paging memory into **Swap** (indicated in orange/red on the memory bar), which slows token generation dramatically. If both physical RAM and Swap are exhausted, the Linux OOM killer will terminate `llama-server` (`Killed` in the log tab). Keep an eye on the **Free** segment before launching large models or high context sizes. When running multiple models in Router Mode (`router_models_max > 1`), set `router_memory_margin_mib` (`--models-memory-margin`, e.g. `8192`–`12288` MiB on AMD UMA systems) in **Options → Llama Server** so `llama-server` automatically evicts older models before memory runs dry.
</details>
<details>
<summary><strong>Why do some models (such as Gemma 3) answer from training data even when Web Search is enabled in Open WebUI?</strong></summary>

Starting with **Open WebUI v0.14+**, web search is executed via **Native Function Calling** (the built-in `search_web` tool) rather than legacy prompt-injected search queries. Models whose GGUF chat template in `llama.cpp` does not support native OpenAI-style tool calls (such as **Gemma 3**) will not invoke `search_web` and will answer from training weights instead. For reliable web search and tool use, select a model with native tool-calling support (such as **Qwen 3**, **Llama 3.1/3.3**, **Mistral/Devstral**, or **GPT-OSS**) and keep `--jinja` enabled in `llama-server` (included in `llm-cc`'s default flags). See [Troubleshooting & Diagnostics](docs/troubleshooting.md#4-web-search-is-toggled-on-but-answers-come-from-training-data) for verification steps.
</details>

### Upstream Dependencies

| Component | Upstream Project | Notes |
| :--- | :--- | :--- |
| **Inference Engine** | [`llama.cpp`](https://github.com/ggml-org/llama.cpp) | `llama-server` binary |
| **Chat Interface** | [Open WebUI](https://github.com/open-webui/open-webui) | Browser UI (`port 3000`) |
| **Speech-to-Text** | [`whisper.cpp`](https://github.com/ggml-org/whisper.cpp) | `whisper-server` or `faster-whisper` wrapper |
| **Text-to-Speech** | [Piper TTS](https://github.com/OHF-Voice/piper1-gpl) | `piper-tts`, `fastapi`, `uvicorn`, `lingua-language-detector` |
| **Web Search** | [SearXNG](https://github.com/searxng/searxng) | Self-hosted meta-search engine |
| **Image Generation** | [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | Optional backend wired into Open WebUI |

---

## Contributing & Looking for Maintainers

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup (`./install.sh --dev`) and pull request guidelines.

`llm-cc` was created out of practical daily need—built iteratively in human–AI pair-programming with Gemini to bridge `llama.cpp` and local companion tools under a clean Linux desktop interface.

**We are actively looking for co-maintainers and contributors** to help shape the next steps of the project! Whether you enjoy Python, GTK3, Web UI (HTML/CSS/JS), Linux packaging (`.deb`, `.rpm`, Flatpak, AUR), Wayland/X11 desktop integration, or testing across NVIDIA/AMD/Intel hardware, your help is very welcome:

* **Bug reports & hardware feedback:** Open an issue with logs from `~/.local/state/llm-cc/` and your GPU/distro setup.
* **Pull requests:** Improvements to UI polish, service installers, automated tests, and packaging are greatly appreciated.
* **Co-maintenance:** If you would like to help triage issues, review PRs, or co-maintain releases long-term, please open an issue or reach out via GitHub Discussions.

---

## License

[GNU AGPLv3](LICENSE)

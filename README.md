<p align="center"><img src="docs/logo.svg?v=2" alt="LLM Control Center Logo" width="84"></p>
<h1 align="center">LLM Control Center (<code>llm-cc</code>)</h1>
<p align="center">A zero-dependency control center for running local <code>llama.cpp</code> models and companion AI services on Linux, macOS, and Windows (WSL2).<br/><em>Built in pair-programming with Gemini.</em></p>

![LLM Control Center Main Window](docs/screenshot.png)

## Why `llm-cc`?

`llm-cc` manages `llama-server` (single-model and dynamic multi-model router mode), live unified memory / VRAM telemetry, Hugging Face GGUF downloads, and companion AI services from one self-contained interface built purely on the Python 3.11+ standard library—requiring no Electron, Node.js, or GTK3 runtime.

## Quick Start

1. **Install `llama.cpp`:** Ensure `llama-server` is in your `PATH` (or configure its binary path in `config.toml`).
2. **Install `llm-cc`:** Download a pre-built `.deb`, `.rpm`, portable `.AppImage`, `PKGBUILD`, or `llm-cc.nix` from [GitHub Releases](https://github.com), or install from source:
   ```bash
   git clone https://github.com && cd llm-cc
   ./install.sh          # or ./install.sh --dev for symlinks
   ```
3. **Launch:**
   ```bash
   llm-cc                # Start server in foreground on http://127.0.0.1:8099
   llm-cc --open         # Start background server if needed & open in default browser
   llm-cc --app          # Start background server if needed & open frameless desktop window
   ```

## Platform & Hardware Compatibility

- **Linux (`x86_64`) — Desktop & Headless Servers (Tested / Primary):** Verified on X11 & Wayland with AMD Unified Memory (UMA / Strix Halo) telemetry, `systemd --user` + `loginctl enable-linger`, or `cron @reboot`.
- **Linux (`x86_64`) — NVIDIA & Intel GPUs (Implemented / Untested):** Dedicated VRAM telemetry via `nvidia-smi` and DRM sysfs is built in; hardware reports are welcome.
- **Linux (`aarch64` / ARM64), macOS & Windows WSL2 (Designed / Untested):** Pure Python 3.11+ runtime with `launchd` support on macOS and `systemd`/`cron` support inside WSL2.

## Documentation

- **[Visual UI Tour](docs/gui-tour.md)** — Full gallery of all 14 screenshots (dashboard, Hugging Face GGUF downloader, service installer/uninstaller, themes, custom services, and live TOML editor).
- **[System Architecture](docs/architecture.md)** — Process groups, `~/.local/state/llm-cc/` coordination, AMD UMA/GTT accounting, and Open WebUI auto-wiring.
- **[Configuration Reference](docs/configuration.md)** — Complete reference for `[general]`, `[ui]`, `[ui.custom_theme]`, `[llama]`, `[services.*]`, and per-model `model.conf`.
- **[Companion Services & Installer](docs/services-and-installer.md)** — `uv`/`venv` environments, OpenAI-compatible STT/TTS proxies, SearXNG, and dry-run uninstall safeguards.
- **[Troubleshooting & Diagnostics](docs/troubleshooting.md)** — Parallel Ollama ports, Open WebUI settings, native tool-calling for web search, and KV-cache tuning.

## Key Features

- **Single-Model & Multi-Model Router Mode:** Launch individual GGUF models (`llm-run`) or dynamic on-demand routing (`llm-router` with `router_models_max` and `router_memory_margin_mib`), plus per-model `model.conf` tuning.
- **Segmented Memory & KV Context Bars:** Tracks System RAM, VRAM/GTT (without double-counting UMA), Free memory, OS Reserve, Swap warnings, and per-model Weights / Active KV Tokens / Free KV Cache.
- **Full Local Model Management (`⋮` Menu):** Native zero-dependency GGUF header inspection (architecture, quantization, layer count, max context, and estimated VRAM + KV footprint), local folder & Ollama blob/manifest importer (symlink, hardlink, or copy), zero-copy symlink profile duplication, safe rename/delete, and hardware-tailored **Auto-Tune Preset** (optimizing context size, KV-cache quantization, and sampling flags for your machine's detected RAM/VRAM) with a diff preview.
- **Built-in Hugging Face GGUF Downloader:** Sortable file table, automatic split-shard grouping, Vision `mmproj` pairing, three-tier free RAM/VRAM fit check, and hardware-tuned `model.conf` creation.
- **Companion & Custom Services:** One-click `uv`/`venv` installer and dry-run uninstaller for **Open WebUI**, **Whisper STT**, **Piper TTS** (multilingual), and **SearXNG**, plus one-click presets for **ComfyUI**, **Automatic1111**, **InvokeAI**, **LiteLLM**, and **MCP Proxy**.
- **Dynamic VRAM Arbitration (Opt-in):** Transparent HTTP/1.1 + WebSocket reverse-proxy orchestration (`bin/llm-arbitrate.py`) with built-in hooks for **ComfyUI**, **Automatic1111/Forge**, **InvokeAI**, and **Generic** services—automatically unloading LLMs before heavy diffusion/inference triggers and reclaiming companion VRAM afterward.
- **Themes, Security & Live Logs:** 13 built-in themes (including **Muted Light/Dark Subtle**), live WYSIWYG `[ui.custom_theme]` editor (colors, corner radius, button style), LAN token auth, live-validated `config.toml` editor, and incremental folder-style log tabs.

## Configuration & CLI Tools

On first run, `llm-cc` creates `~/.config/llm-cc/config.toml` from `config/config.example.toml`. Server bind settings (`host`, `port`, `token`, `theme`) live under `[ui]`, custom palettes under `[ui.custom_theme]`, and optional backends under `[services.*]`.

- `llm-cc` (`--open`, `--app`, `--host`, `--port`, `--token`, `--restart`) — Main Web UI server and launcher.
- `llm-run <model>` / `llm-router` — Direct CLI wrappers for single-model or dynamic router mode.
- `whisper-run` / `tts-run` / `websearch-run` — Standalone OpenAI-compatible STT, multilingual TTS, and SearXNG runners.

## FAQ & Troubleshooting

- **Memory usage above `.gguf` size:** Runtime memory also includes the KV cache (`CTX_SIZE`), compute buffers, and `mmproj` weights. Adding `-ctk q8_0 -ctv q8_0` to `EXTRA_ARGS` roughly halves KV-cache usage.
- **Web search in Open WebUI:** Select models whose chat template supports native tool calls (`search_web`), such as Qwen 3, Llama 3.1/3.3, Mistral/Devstral, or GPT-OSS, with `--jinja` active. See [Troubleshooting](docs/troubleshooting.md) for details.

## Contributing & License

Contributions, hardware reports (NVIDIA, Intel, ARM64, macOS, WSL2), and co-maintainers are welcome—see [CONTRIBUTING.md](CONTRIBUTING.md). Licensed under [GNU AGPLv3](LICENSE).

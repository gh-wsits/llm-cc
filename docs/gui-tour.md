# Visual UI Tour

A concise walkthrough of **LLM Control Center (`llm-cc`)** and its main workflows.

---

## 1. Main Window: Models, Memory & Companion Services

![LLM Control Center Main Window](screenshot.png)

| Area | Key Capabilities |
| :--- | :--- |
| **Left Panel — Models & Server** | Browse `models_dir` with file size, context length, Vision (`mmproj`) support, and live status (`Active`, `Loaded`, `Loading…`, `Router`). Launch either a single model (**Start Model**) or dynamic on-demand routing (**Start Router**). |
| **Per-Model Config (`model.conf`)** | Expandable editor for per-model context window (`CTX_SIZE`), sampling (`TEMP`, `TOP_P`, `TOP_K`, `MIN_P`), prompt cache reuse, and custom `llama-server` flags. |
| **System Memory Bar** | Separates **RAM** (blue), **VRAM/GTT** (purple, without double-counting AMD Unified Memory), **Free** memory, **OS Reserve**, and **Swap** (amber/orange/red early OOM warning). |
| **Model & KV Context Bar** | Breaks down loaded model weights, active KV context tokens (`/slots`), and pre-allocated KV cache—stacking individual bars for every loaded model in Router Mode. |
| **Left Panel — Companion Services** | Install, toggle, or uninstall **Open WebUI**, **Whisper STT**, **Piper TTS**, **SearXNG**, and custom services in a compact 2-column grid with live status dots—plus a **Launch** button for web frontends once reachable. |
| **Right Panel — Live Logs** | Incremental log streaming in wrapping tabs with auto-follow, **Jump to Bottom**, and **Clear Log**. |
| **Appearance & Themes** | Includes **System (Auto)**, 11 light/dark presets, and a live custom color editor under **Options → UI Theme**. |

---

## 2. Built-in Hugging Face GGUF Downloader

![Hugging Face GGUF Model Downloader](Download_Model.png)

* **Repository Lookup:** Enter any Hugging Face repository ID (e.g., `bartowski/Qwen2.5-Coder-32B-Instruct-GGUF`) and click **Fetch Files**.
* **Smart Shard & Vision Grouping:** Split GGUF shards (`-00001-of-00003.gguf`) are grouped automatically, and compatible `mmproj` Vision projectors can be included with one click.
* **Ready to Run:** Checks free RAM/VRAM fit and creates a pre-configured `model.conf` inside `models_dir` as soon as the download completes.

---

## 3. In-App Companion Service Installer

![Companion Service Installer Dialog](service_installer.png)

* **Isolated Setup:** Click **Install** next to **Open WebUI**, **Whisper STT**, **Piper TTS**, or **SearXNG** to provision each service in its own virtual environment (`uv` or `venv`) with zero manual CLI steps.
* **Live Progress & Auto-Start:** Follow real-time installation logs and optionally enable **Start service after installation** to launch immediately.
* **Clean Uninstall:** Remove installed environments anytime via the trash icon next to the service switch without touching system-wide packages.

---

## 4. Settings, Validation & Custom Service Presets (`Options…`)

![Options Dialog — Custom Services & Presets](options_custom_services.png)

* **Validated Configuration:** Open **⚙ Settings → Options…** to edit global paths, `llama-server` flags, default sampling values, UI theme/auth, background autostart, and multilingual Piper voice mappings with built-in plausibility checks before saving.
* **One-Click Custom Service Presets:** Under **Custom Services**, click **+ ComfyUI**, **+ Automatic1111**, **+ InvokeAI**, **+ LiteLLM**, or **+ MCP Proxy** to add pre-configured templates—complete with automatic **Launch URL** synchronization from the port and `--port` CLI flags.

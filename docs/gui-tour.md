# Visual GUI Tour

A concise walkthrough of **LLM Control Center (`llm-cc`)** and its main workflows.

---

## 1. Main Window: Models, Memory & Companion Services

![LLM Control Center Main Window](screenshot.png)

* **Left Panel — Model Management & Server Control:**
  * Browse local model directories in `models_dir`, inspect file size, context length, Vision (`mmproj`) support, and live runtime status (`Active`, `Loaded`, `Loading…`, or `Router`).
  * Expand **Model Configuration (`model.conf`)** to adjust per-model context window (`CTX_SIZE`), sampling values (`TEMP`, `TOP_P`, `TOP_K`, `MIN_P`), prompt cache reuse, or custom `llama-server` flags.
  * Launch either a single model (**Start Model**) or multi-model on-demand routing (**Start Router**).
* **Segmented Memory & KV Context Bars:**
  * **System Memory Bar:** Separates **RAM** (blue), **VRAM/GTT** (purple, without double-counting AMD Unified Memory), **Free** memory, **OS Reserve**, and **Swap** (amber/orange/red early OOM indicator).
  * **Model & KV Context Bar:** Displays model weights, active KV context tokens (`/slots`), and pre-allocated KV cache.
* **Right Panel — Companion Services & Multi-Row Live Logs:**
  * Toggle **Piper TTS**, **Whisper STT**, **Open WebUI**, **SearXNG Search**, and any custom services independently, with status icons indicating stopped, starting, ready, or error states.
  * Web frontends with a configured URL provide a **Launch** button right next to their switch once the port is reachable.
  * Live logs stream incrementally in automatically wrapping multi-row tabs so narrowing the window never clips controls.

---

## 2. Built-in Hugging Face GGUF Downloader

![Hugging Face GGUF Model Downloader](Download_Model.png)

* Enter any Hugging Face repository ID (for example `bartowski/Qwen2.5-Coder-32B-Instruct-GGUF`) and click **Fetch Files**.
* Split GGUF shards (`-00001-of-00003.gguf`) are grouped automatically, and compatible `mmproj` Vision projectors can be included with one click.
* Upon completion, `llm-cc` creates a ready-to-use `model.conf` inside your models directory.

---

## 3. In-App Companion Service Installer

![Companion Service Installer Dialog](service_installer.png)

* Click **Install** next to **Open WebUI**, **Whisper Speech-to-Text**, **Piper Text-to-Speech**, or **SearXNG Search** to provision each service in an isolated virtual environment (`uv` or `venv`) without manual terminal commands.
* Live progress output and an optional **Start service after installation** toggle get new services running immediately.
* Installed services can be cleanly removed at any time via the trash icon next to their switch (leaving system-wide binaries untouched).

---

## 4. Settings, Validation & Custom Service Presets (`Options…`)

![Options Dialog — Custom Services & Presets](options_custom_services.png)

* Open **⚙ Settings → Options…** to configure global paths, `llama-server` flags, default sampling parameters, multilingual Piper voice mappings, and custom background services—complete with plausibility checks before saving.
* Under **Custom Services**, use **Add Preset…** to add pre-configured templates for **ComfyUI**, **Automatic1111 WebUI**, **InvokeAI**, **LiteLLM Proxy**, or **MCP OpenAPI Proxy**, complete with optional **Launch URL** buttons so you can switch cleanly between VRAM-heavy frontends.

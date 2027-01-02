# Companion Services, In-App Installer & Uninstaller

All built-in companion services can be installed, configured, started, stopped, and uninstalled directly from the **Companion Services** panel directly from the **Companion Services** card in `llm-cc`.

---

## 1. Python Environments (`uv` vs. `venv`)

| Backend | Priority | Installation Behavior |
| :--- | :--- | :--- |
| **`uv`** | Preferred | Uses `uv tool install --force --upgrade` for `open-webui` and `piper-tts` (overwriting stale shims in `~/.local/bin`). If `uv` is missing, the installer offers to install it to `~/.local/bin/uv`. |
| **`venv`** | Fallback | Creates isolated virtual environments under `~/.local/share/llm-cc/venvs/<service>`. |

> [!TIP]
> **Auto-Start After Setup:** Every in-app installer dialog includes a **Start service after installation** checkbox (enabled by default) to launch the service immediately once setup completes.

---

## 2. Service Details & OpenAI-Compatible Wrappers

| Service (`config.toml` key) | Storage / Install Path | Runtime & API Behavior |
| :--- | :--- | :--- |
| **Open WebUI**<br>`services.ui.open-webui` | `~/.local/share/open-webui/` *(chats & user DB)* | Launched via `open-webui serve --port <port>` with auto-wired backend URLs. |
| **Piper TTS**<br>`services.tts.piper` | `~/ai/piper-voices/` *(`.onnx` + `.onnx.json` from `rhasspy/piper-voices`)* | `bin/tts-run` serves `POST /v1/audio/speech`, strips Markdown, detects sentence languages via `lingua`, and stitches synthesized WAV frames. |
| **Whisper STT**<br>`services.stt.whisper` | `~/ai/whisper-models/` *(GGML models)* | `bin/whisper-run` runs `whisper-server` (or an auto-installed `faster-whisper` wrapper at `~/.local/bin/whisper-server`) on `port + 1000` behind an HTTP/1.1 proxy on `port` (`8081`) that transcodes `/v1/audio/transcriptions` uploads via `ffmpeg` to 16 kHz mono PCM WAV. |
| **SearXNG Search**<br>`services.search.searxng` | `~/ai/searxng/` *(repo + `.venv`)* | Clones `searxng/searxng`, installs dependencies (`-e .`), and generates `settings.yml` with `json` output and `general.contact_url` enabled. |
| **ComfyUI** *(optional)*<br>`services.image.comfyui` | `~/ai/ComfyUI/` *(repo + `.venv`)* | Added via **⚙ Settings → Optional Services…**; installs PyTorch (CUDA or ROCm wheel selection on supported GPUs) and wires `IMAGE_GENERATION_ENGINE=comfyui` into Open WebUI. |

---

## 3. Ownership & External Installation Safeguards

* **Automatic Stop Before Removal:** Running service instances are stopped cleanly before uninstalling so no stale background processes remain.
* **External & System Binaries Untouched:** The uninstaller removes only environments and wrappers managed by `llm-cc` (`~/.local/share/uv/tools/...`, `~/.local/share/llm-cc/venvs/...`, `~/.local/bin/whisper-server` containing `# llm-cc-faster-whisper-wrapper`, or `~/ai/searxng`) and cleans up the `[services.<function>.<technology>]` block in `config.toml`.
* **Context-Aware Data Deletion:** An optional, service-specific checkbox in the uninstall dialog lets users choose whether to delete downloaded voices, Whisper models, the SearXNG checkout, or Open WebUI's user database.

---

## 4. Dynamic VRAM Arbitration & Transparent Proxy Orchestration

### What Is “Arbitrate VRAM” and Why Does It Exist?

Normally, running a large LLM alongside an image or audio generator (such as **ComfyUI**, **Automatic1111/Forge**, or **InvokeAI**) on the same GPU forces a painful trade-off: either you shrink both models into small quantizations so they fit in VRAM simultaneously, or an unattended workflow crashes with an **Out-of-Memory (OOM)** error (or slows to a crawl via system RAM swapping) as soon as the second tool allocates weights.

**Dynamic VRAM Arbitration** turns `llm-cc` into a transparent, bidirectional GPU memory broker. External clients, agent pipelines, MCP tools, and browser tabs continue talking to the companion service on its normal port (`8188` for ComfyUI) without any reconfiguration, while `llm-cc` automatically evicts idle models right before heavy GPU inference starts—and reclaims VRAM again when the LLM is needed next.

### When You Need It (and When You Don’t)

* **When it shines:**
  * **Unattended multi-step agent workflows:** E.g., an LLM writes an image prompt, sends it to ComfyUI via API, and a Vision LLM inspects the generated image afterward.
  * **Constrained VRAM budgets (8 GB – 24 GB GPUs):** Lets you run full-quality LLM quantizations and full diffusion checkpoints sequentially on the same card without manual unloading.
* **When you do *not* need it:**
  * If you only run LLMs (use `llama-server` Router Mode with `--models-max` instead).
  * If your machine has enough VRAM or Unified Memory (e.g., 64 GB – 128 GB UMA) to keep both the LLM and your companion models loaded side by side at all times.

### How the Transparent Proxy & Two-Way Handshake Work

1. **Automatic Port Offset (`port` → `port + 10000`):**
   * When **Arbitrate VRAM** is enabled for a custom service (for example ComfyUI on port `8188`), `llm-cc` automatically rewrites the service launch command to bind internally on `127.0.0.1:18188` (`port + 10000`) and binds its own lightweight Python stdlib HTTP/1.1 + WebSocket reverse-proxy to the public port `8188`.
   * You do **not** need to modify your command line or external client URLs—both `--port 8188`, `-p 8188`, `--port=8188`, and positional port arguments are rewritten automatically, and WebSocket streams (such as ComfyUI's live progress events) pass through untouched.
2. **Direction 1 — Companion Needs VRAM (Pre-Inference Eviction):**
   * Browsing the companion UI, loading workflows, or polling status endpoints passes straight through without unloading your LLM.
   * Only when an incoming HTTP request matches the service's **Trigger Hook** (e.g., `POST /prompt` in ComfyUI) does `llm-cc` briefly hold the request, check free VRAM against `min_free_vram_gb` (default `6.0 GB`), unload active `llama-server` router models (or stop a standalone single-model server), wait until free GPU memory reaches the threshold, and then forward the request.
3. **Direction 2 — LLM Needs VRAM Again (Bidirectional Reclamation):**
   * When `reclaim_from_companions = true` (default) and you subsequently start or load an LLM in `llm-cc`, `llm-cc` fires the companion service's **Cleanup Hook** (e.g., ComfyUI's `POST /free`) so the companion releases its cached diffusion weights before `llama-server` allocates memory.

### Understanding Hooks, Built-in Presets & Generic Hooks

In VRAM Arbitration, **hooks** are simply HTTP request patterns that tell `llm-cc` *when* a service is about to allocate heavy VRAM (**Trigger Hook**) and *how* to ask that service to release VRAM afterward (**Cleanup Hook**):

| Preset (`arbitration_preset`) | Trigger Hook *(Unloads LLM before forwarding)* | Cleanup Hook *(Frees companion VRAM before LLM start)* |
| :--- | :--- | :--- |
| **ComfyUI Hooks** (`comfyui`) | `POST ^/prompt/?$` | `POST /free` with `{"unload_models": true, "free_memory": true}` |
| **A1111 / Forge Hooks** (`a1111`) | `POST ^/sdapi/v1/(txt2img\|img2img)/?$` | `POST /sdapi/v1/unload-checkpoint` |
| **InvokeAI Hooks** (`invokeai`) | `POST ^/api/v1/queue/[^/]+/enqueue_batch/?$` | `POST /api/v1/models/empty_model_cache` |
| **Generic Hook** (`generic`) | `POST ^/(generate\|predict\|infer\|prompt)/?$` *(overridable)* | Optional / none by default *(overridable)* |

#### How to Configure Custom Services & Why Custom Hooks Are Often Unnecessary

* **Zero-code setup via UI:** Under **Options… → Custom Services**, simply enable **Arbitrate VRAM** on your service row and pick the matching preset (`ComfyUI Hooks`, `A1111 / Forge Hooks`, `InvokeAI Hooks`, or `Generic Hook`). `llm-cc` automatically enables `[vram_arbitration]` in `config.toml` and displays an **`Arbitrated`** badge on the Dashboard.
* **Customizing Generic Hooks in `config.toml`:** For custom inference servers (such as audio, video, or OCR APIs), select `Generic Hook` (or set `arbitration_preset = "generic"`) and optionally override `trigger_method`, `trigger_path` (regex), `cleanup_method`, `cleanup_path`, and `cleanup_body` under `[services.custom.<id>]`.
* **Why you often do not need a Cleanup Hook at all:** Many standalone Python inference workers allocate GPU memory only for the duration of a single HTTP request and free it automatically once the response finishes. In that case, the **Trigger Hook** alone (`Generic Hook` with an empty `cleanup_path`) is completely sufficient to evict the LLM before the job starts—no custom unload endpoint needs to be implemented in your service.

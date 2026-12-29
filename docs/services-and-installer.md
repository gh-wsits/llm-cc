# Companion Services, In-App Installer & Uninstaller

All built-in companion services can be installed, configured, started, stopped, and uninstalled directly from the **Companion Services** panel in both the GTK3 desktop app (`llm-cc`) and the headless Web UI (`llm-web` / `llm-cc --web`).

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

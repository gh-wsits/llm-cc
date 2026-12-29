# Companion Services, In-App Installer & Uninstaller

All four companion services can be installed, configured, started, stopped, and uninstalled directly from the **Companion Services** panel in `llm-cc`.

## 1. Python Environments (`uv` vs. `venv`)
* **Preferred (`uv`)**: Uses `uv tool install --force --upgrade` for `open-webui` and `piper-tts` (overwriting stale shims in `~/.local/bin`). If `uv` is not installed yet, the installer offers to install it to `~/.local/bin/uv`.
* **Fallback (`venv`)**: Creates isolated virtual environments under `~/.local/share/llm-cc/venvs/<service>`.

## 2. Service Details & OpenAI-Compatible Wrappers
* **Open WebUI (`services.ui.open-webui`)**: Launched via `open-webui serve --port <port>`. User data and chats live in `~/.local/share/open-webui/`.
* **Piper TTS (`services.tts.piper`)**: Downloads selected `.onnx` + `.onnx.json` models from `rhasspy/piper-voices` into `~/ai/piper-voices`. `bin/tts-run` serves `POST /v1/audio/speech`, strips Markdown formatting, detects sentence languages via `lingua`, and stitches synthesized WAV frames.
* **Whisper STT (`services.stt.whisper`)**: Downloads the chosen GGML model into `~/ai/whisper-models/` (and installs a `faster-whisper` wrapper at `~/.local/bin/whisper-server` if no native `whisper-server` is present). `bin/whisper-run` runs `whisper-server` on `port + 1000` behind an HTTP/1.1 proxy on `port` (`8081`) that transcodes incoming `/v1/audio/transcriptions` uploads via `ffmpeg` to 16 kHz mono PCM WAV before forwarding to `/inference`.
* **SearXNG Search (`services.search.searxng`)**: Clones `searxng/searxng` into `~/ai/searxng`, creates `~/ai/searxng/.venv`, installs `setuptools`, `wheel`, `requirements.txt`, and `-e .`, and generates `settings.yml` with `json` output and `general.contact_url` enabled.
* **ComfyUI Image Generation (`services.image.comfyui`, optional)**: Added via **⚙ Settings → Optional Services…**, clones `comfyanonymous/ComfyUI` into `~/ai/ComfyUI`, installs PyTorch (with CUDA or ROCm wheel selection on supported GPUs) into `~/ai/ComfyUI/.venv`, and wires `IMAGE_GENERATION_ENGINE=comfyui` into Open WebUI.
* **Auto-Start Option in Installer**: Every in-app service installation dialog includes a **Start service after installation** checkbox (enabled by default) that launches the service immediately once setup succeeds.

## 3. Ownership & External Installation Safeguards
* **Running-Service Protection**: Install and uninstall actions are blocked while the service is running or its port is occupied.
* **External/System Binaries Untouched**: The uninstaller only deletes environments and wrappers created by `llm-cc` (`~/.local/share/uv/tools/...`, `~/.local/share/llm-cc/venvs/...`, `~/.local/bin/whisper-server` with `# llm-cc-faster-whisper-wrapper`, or `~/ai/searxng`). System-wide installations remain untouched; uninstalling removes the `[services.<function>.<technology>]` section from `config.toml`.
* **Context-Aware Data Deletion**: An optional, service-specific checkbox in the uninstall dialog lets users delete downloaded voices, Whisper models, the SearXNG checkout, or Open WebUI's user database.

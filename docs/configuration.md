# Configuration Reference

Global settings live in `~/.config/llm-cc/config.toml` (copied from `config/config.example.toml` on first launch). Per-model overrides live in `<models_dir>/<model-name>/model.conf`.

## 1. Global Sections (`config.toml`)
* **`[general]`**: `models_dir` (`~/ai/models/llm-cc`), `state_dir` (`~/.local/state/llm-cc`), `refresh_interval_ms` (`800` — UI polling interval for process states, TCP socket health checks, memory/VRAM bars, KV context slots, and live log streaming), `include_free_swap` (`false`), `swap_warn_percent` (`50`), `swap_crit_percent` (`80`), optional `browser_label` & `browser_url` overrides for the action bar browser button, plus saved `window_width`, `window_height`, `logs_collapsed` (`false`), `model_conf_expanded` (`false`), and `paned_position`.
* **`[llama]`**: `binary` (`llama-server`), `host` (`0.0.0.0`), `port` (`8080`), `alias` (`llm-cc`), `default_ctx_size` (`32768`), `default_temp`, `default_top_p`, `default_top_k`, `default_min_p`, `default_cache_reuse` (`256`), `global_extra_args` (`-fa on -ngl 99`), `router_models_max` (`1`), and `router_memory_margin_mib` (`0` — free memory reserve in MiB for Router Mode via `--models-memory-margin`; `0` = disabled, enables `/models` per-model memory buffer tracking and LRU eviction. **AMD UMA / Strix Halo tip:** `llama-server` checks free GPU/GTT pool space rather than `/proc/meminfo` `MemAvailable`, so normal host CPU processes and OS reserve are not subtracted automatically—add your typical host RAM + OS reserve, e.g. `8192`–`12288` MiB, on top of your desired free memory target).
* **`[services.ui.open-webui]`**: `enabled`, `label`, `port` (`3000`), `command` (`open-webui serve --port 3000`). Setting `enabled = false` disables the service switch with an explanatory tooltip while keeping its log tab accessible for diagnostics.
* **`[services.stt.whisper]`**: `enabled`, `label`, `port` (`8081`), `binary` (`whisper-server`), `host` (`0.0.0.0`), `model` (`~/ai/whisper/ggml-large-v3-turbo.bin`), `language` (`auto`), `extra_args` (`-fa`).
* **`[services.tts.piper]`**: `enabled`, `label`, `port` (`8082`), `host` (`127.0.0.1`), `python_bin` (`~/.local/share/uv/tools/piper-tts/bin/python`), `voices_dir` (`~/ai/piper-voices`), `default_lang` (`en`).
* **`[services.tts.piper.voices]`**: Maps ISO 639-1 language codes (`de`, `en`, `fr`, `pl`, `nl`, `es`, `it`, `pt`, or any custom code) to `.onnx` voice filenames. `tts-run` loads all listed voices at startup and restricts `lingua-language-detector` to those exact languages for fast sentence-level switching.
* **`[services.search.searxng]`**: `enabled`, `label`, `port` (`8888`), `working_dir` (`~/ai/searxng`), `python_bin` (`~/ai/searxng/.venv/bin/python`), `settings_path` (`~/ai/searxng/settings.yml`), `secret_key`.
* **`[services.custom.<id>]`**: Dynamic user-defined companion services (`enabled`, `label`, `port`, optional `url` for a browser Launch button, `command`)—also configurable via built-in templates (**Add Preset…** for ComfyUI, Automatic1111, InvokeAI, LiteLLM, or MCP Proxy) in **Options… → Custom Services**. Each entry appears automatically in the Companion Services grid (with TCP socket health indicator if `port > 0`, or process-only check if `port = 0`), gets its own log tab (`custom_<id>.log`), and is controllable from `llm-tray`.

## 2. Per-Model Configuration (`model.conf`)
Shell-compatible variables placed inside each model folder:
* `DESCRIPTION`: Friendly label shown in the model table.
* `CTX_SIZE`, `CACHE_REUSE`, `TEMP`, `TOP_P`, `TOP_K`, `MIN_P`: Override `[llama]` defaults for that model.
* `EXTRA_ARGS`: Model-specific flags passed by `llm-run` (e.g., `--reasoning-budget 0` or `--image-max-tokens 2048`).
* **Vision Projectors**: Any `*mmproj*.gguf` file in the model folder is automatically passed via `--mmproj` in both single-model and router modes.

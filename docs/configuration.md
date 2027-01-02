## Configuration Reference

Global settings live in `~/.config/llm-cc/config.toml` (auto-created from `config/config.example.toml` on first launch). Per-model overrides live in `<models_dir>/<model-name>/model.conf`.

---

### 1. Global Settings (`config.toml`)

#### `[general]` — Paths, UI & System Monitoring

| Key | Default | Description |
| :--- | :--- | :--- |
| `models_dir` | `~/ai/models/llm-cc` | Root directory containing model folders |
| `state_dir` | `~/.local/state/llm-cc` | Directory for runtime logs and PID/state files |
| `refresh_interval_ms` | `800` | UI polling interval for process states, TCP health checks, RAM/VRAM bars & live logs |
| `include_free_swap` | `false` | Include free swap space in available memory calculations |
| `swap_warn_percent` | `50` | Swap usage threshold (%) for warning state |
| `swap_crit_percent` | `80` | Swap usage threshold (%) for critical state |
| `browser_label` | *(optional)* | Custom label for the action bar browser button |
| `browser_url` | *(optional)* | Custom URL override for the action bar browser button |
| `window_width` / `window_height` | *(auto)* | Saved main window dimensions |
| `model_conf_expanded` | `false` | Remembers whether the `model.conf` editor expander is open |
| `paned_position` | *(auto)* | Saved vertical divider position above the log panel |

#### `[ui]` — Control Center Interface & Auth

| Key | Default | Description |
| :--- | :--- | :--- |
| `host` | `127.0.0.1` | Bind address for `llm-cc` (use `0.0.0.0` for LAN access on servers) |
| `port` | `8099` | TCP port for the web UI and REST API |
| `token` | `""` | Optional access token (enforces login session cookie + `Authorization: Bearer <token>`) |
| `theme` | `"system"` | Web UI theme (`"system"`, `"custom"`, or any preset listed in **Options → Web UI Theme**) |
| `[web.custom_theme]` | `{}` | Optional CSS hex color overrides (`bg`, `panel`, `panel_2`, `border`, `text`, `muted`, `accent`, `input_bg`, `log_bg`) | Optional table of custom CSS hex colors (`bg`, `panel`, `panel_2`, `border`, `text`, `muted`, `accent`, `input_bg`, `log_bg`) editable via **Options → Web UI Theme** |

#### `[llama]` — `llama-server` & Router Mode

| Key | Default | Description |
| :--- | :--- | :--- |
| `binary` | `llama-server` | Path or command name of the `llama.cpp` server binary |
| `host` / `port` | `0.0.0.0` / `8080` | Bind address and port for the inference server |
| `alias` | `llm-cc` | Model alias exposed via the OpenAI-compatible API |
| `default_ctx_size` | `32768` | Default context window size (`-c`) |
| `default_temp` | — | Default sampling temperature |
| `default_top_p` / `default_top_k` | — | Default nucleus / top-k sampling values |
| `default_min_p` | — | Default min-p sampling threshold |
| `default_cache_reuse` | `256` | KV-cache reuse token threshold (`--cache-reuse`) |
| `global_extra_args` | `-fa on -ngl 99` | Extra CLI flags appended to every `llama-server` launch |
| `router_models_max` | `1` | Max simultaneously loaded models in Router Mode |
| `router_memory_margin_mib` | `0` | Free memory reserve in MiB (`--models-memory-margin`). `0` = disabled |

> [!TIP]
> **AMD UMA / Strix Halo (`router_memory_margin_mib`):** `llama-server` checks free GPU/GTT pool space rather than `/proc/meminfo` `MemAvailable`, so normal host CPU processes and OS caches are not subtracted automatically. Add your typical host RAM + OS reserve (e.g., `8192`–`12288` MiB) on top of your desired free memory target to enable reliable `/models` per-model buffer tracking and LRU eviction.

#### `[services.*]` — Companion Services

| Section | Default Port | Key Options & Defaults |
| :--- | :--- | :--- |
| `[services.ui.open-webui]` | `3000` | `enabled`, `label`, `port`, `command` (`open-webui serve --port 3000`) |
| `[services.stt.whisper]` | `8081` | `enabled`, `label`, `port`, `binary` (`whisper-server`), `host` (`0.0.0.0`), `model` (`~/ai/whisper/ggml-large-v3-turbo.bin`), `language` (`auto`), `extra_args` (`-fa`) |
| `[services.tts.piper]` | `8082` | `enabled`, `label`, `port`, `host` (`127.0.0.1`), `python_bin` (`~/.local/share/uv/tools/piper-tts/bin/python`), `voices_dir` (`~/ai/piper-voices`), `default_lang` (`en`) |
| `[services.tts.piper.voices]` | — | Maps ISO 639-1 language codes (`de`, `en`, `fr`, `pl`, `nl`, `es`, `it`, `pt`, or custom) to `.onnx` voice filenames |
| `[services.search.searxng]` | `8888` | `enabled`, `label`, `port`, `working_dir` (`~/ai/searxng`), `python_bin` (`~/ai/searxng/.venv/bin/python`), `settings_path` (`~/ai/searxng/settings.yml`), `secret_key` |
| `[services.custom.<id>]` | *(user)* | `enabled`, `label`, `port`, optional `url` (for a browser Launch button), `command` |

* **Disabling built-in services:** Setting `enabled = false` disables the service switch with an explanatory tooltip while keeping its log tab accessible for diagnostics.
* **Multi-language Piper TTS:** `llm-tts` preloads all voices listed in `[services.tts.piper.voices]` at startup and restricts `lingua-language-detector` to those exact languages for fast sentence-level switching.
* **Custom Services & Presets:** User-defined `[services.custom.<id>]` entries can also be created via built-in templates (**Add Preset…** for ComfyUI, Automatic1111, InvokeAI, LiteLLM, or MCP Proxy) in **Options… → Custom Services**. Each entry automatically appears in the Companion Services grid (with TCP socket health indicator if `port > 0`, or process-only check if `port = 0`), gets its own log tab (`custom_<id>.log`).

---

### 2. Per-Model Configuration (`model.conf`)

Shell-compatible variables placed inside each model folder (`<models_dir>/<model-name>/model.conf`):

| Variable | Description | Example |
| :--- | :--- | :--- |
| `DESCRIPTION` | Friendly label shown in the model table | `"Qwen 3 32B (Q4_K_M)"` |
| `CTX_SIZE` | Overrides `default_ctx_size` for this model | `65536` |
| `CACHE_REUSE` | Overrides `default_cache_reuse` | `512` |
| `TEMP`, `TOP_P`, `TOP_K`, `MIN_P` | Overrides `[llama]` sampling defaults | `TEMP=0.7` |
| `EXTRA_ARGS` | Model-specific CLI flags passed by `llm-run` | `"--reasoning-budget 0"` |

> [!NOTE]
> **Vision Projectors:** Any `*mmproj*.gguf` file found in the model folder is automatically passed via `--mmproj` in both single-model and router modes.

#### GGUF Inspection & Manual Hardware Auto-Tune (`⋮` Menu)

Selecting any model displays its parsed GGUF metadata (**Architecture**, **Quantization**, **Layers**, **Training Max Context**, and **Estimated Memory + KV Cache**) above the `model.conf` fields. Via the **Models (`⋮`)** menu, you can run **Auto-Tune Preset** to optimize the selected model specifically for your current machine's hardware (detected RAM, Unified Memory, or dedicated GPU VRAM budget) and GGUF architecture—calculating tailored values (`CTX_SIZE`, `-ctk`/`-ctv` KV quantization, `-fa`, `-ngl 99`, `--jinja`, and reasoning/coding sampling thresholds) with a side-by-side **Current → Recommended** diff before applying.

> [!TIP]
> **Why Auto-Tune Uses a Confirmation Preview (and Only Prompts in Single-Model Mode When Enabled):**
> * **Optional Single-Model Start Prompt (`auto_tune_on_start`):** You can enable **Auto-tune model settings before starting in Single-Model mode** under **Options… → Llama Server** to automatically review and apply hardware-tuned settings before launching a standalone model (**Apply & Start** or **Start As-Is**).
* **Unpredictable Router Combinations:** In dynamic **Router Mode** (`llm-router` with `router_models_max > 1`), `llama-server` loads models on demand based on incoming API requests. Because it cannot be known in advance which combination of models will reside in memory simultaneously, a single automatic cap would either under-utilize single-model capacity or guess wrong for multi-model pairings.
> * **Full User Control & Non-Destructive Overrides:** Showing a diff preview before writing `model.conf` ensures hand-tuned context sizes, custom sampling parameters, or experimental flags are never silently overwritten when switching models.

### `[vram_arbitration]` & Per-Service Arbitration Keys

Optional top-level settings for transparent reverse-proxy VRAM arbitration between `llama-server` and custom companion services (see [Companion Services & Installer](services-and-installer.md#4-dynamic-vram-arbitration--transparent-proxy-orchestration)):

| Key | Default | Description |
| :--- | :--- | :--- |
| `enabled` | `false` | Master toggle for transparent VRAM arbitration proxies (`true` when enabled via **Options… → Custom Services**). |
| `min_free_vram_gb` | `6.0` | Minimum free GPU/unified memory (in GiB) required before forwarding a companion inference trigger request. |
| `evict_timeout_sec` | `10.0` | Maximum seconds to wait for GPU memory to drop below the threshold after unloading active LLM models. |
| `reclaim_from_companions` | `true` | Sends the companion preset's cleanup hook (e.g. ComfyUI `POST /free`) before starting `llama-server`. |

Per-service keys inside `[services.custom.<id>]`: `arbitrate_vram` (`bool`), `arbitration_preset` (`"comfyui"`, `"a1111"`, `"invokeai"`, `"generic"`), `internal_port` (`int`, defaults to `port + 10000`), and optional overrides `trigger_method`, `trigger_path`, `cleanup_method`, `cleanup_path`, `cleanup_body`.

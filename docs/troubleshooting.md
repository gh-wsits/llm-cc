# Troubleshooting & Diagnostics

> [!IMPORTANT]
> **Scope of Support:** `llm-cc` is a process manager, launcher, and configuration wrapper—it does **not** develop, maintain, or support the underlying AI engines or companion tools (`llama.cpp`, Open WebUI, Piper TTS, Whisper, SearXNG, ComfyUI, or custom services).
> * **Report to `llm-cc`:** Bugs in the `llm-cc` GUI, tray icon, `config.toml` / `model.conf` parsing, process lifecycle, built-in port auto-wiring, or the in-app installer/uninstaller.
> * **Report upstream:** Application bugs, model inference behavior, and GPU/driver issues belong to the respective upstream projects.
> * **Integration parameters:** Service-specific CLI flags, ports, environment variables, and API parameters needed to run or integrate a tool must be obtained from that tool's documentation or maintainers—not from `llm-cc`.

### Quick Symptom & Fix Matrix

| Symptom | Root Cause | Solution |
| :--- | :--- | :--- |
| **Open WebUI shows extra models** or `LLM: Stopped` while replies still arrive | A system-wide `ollama.service` is active on port `11434`. | Run `sudo systemctl stop ollama` to use `llama-server` exclusively, then start your model or router in `llm-cc`. |
| **Open WebUI ignores updated ports** or service endpoints | Started outside `llm-cc` or stale settings persisted in `webui.db`. | Always launch Open WebUI via `llm-cc` (injects `ENABLE_PERSISTENT_CONFIG=False` and live `OPENAI_API_BASE_URL`, `AUDIO_*`, and `SEARXNG_QUERY_URL` variables). |
| **Assistant replies in English** after using Call Mode | Open WebUI's interactive **Call** mode injects an English voice-assistant system prompt into that thread. | Use the standard **Microphone** icon in the message input box inside a normal chat thread. |
| **High VRAM/GTT usage** or Swap pressure | Unquantized FP16 KV-cache consumes excessive unified memory. | Add `-ctk q8_0 -ctv q8_0` to `EXTRA_ARGS` in `model.conf` (or `global_extra_args` in `config.toml`) to halve KV-cache memory, and watch the **Free** / **Swap** bars. |

---

### Web Search Is Toggled On, but Answers Come from Training Data

* **Why this happens (Open WebUI v0.14+ Native Tool Calling):** Starting with Open WebUI v0.14+, web search relies on **Native Function Calling** (the model must invoke the built-in `search_web` tool) rather than legacy prompt-based query generation. Models without native tool-calling support in their `llama.cpp` chat template (such as **Gemma 3**) ignore the tool and answer directly from training weights—even when **Web Search** is enabled in the chat **`+`** menu.

#### Step-by-Step Fix

1. **Switch to a tool-calling-capable model:** Use models with native OpenAI tool-call support such as **Qwen 3**, **Llama 3.1 / 3.3**, **Mistral / Devstral**, or **GPT-OSS**.
2. **Verify `--jinja` is active:** Ensure `--jinja` is set in `llama-server` (`global_extra_args` in `config.toml` or `EXTRA_ARGS` in `model.conf`—enabled by default in `llm-cc`) so `llama-server` parses tool-call tokens properly.
3. **Confirm live search execution:**
   * Open the **`+`** menu in Open WebUI's chat bar and verify **Web Search** is toggled on.
   * Watch the **SearXNG Search** log tab in `llm-cc`: a live query logs `GET /search?q=...&format=json HTTP/1.1 200`, and Open WebUI displays a collapsible **Searched X sites** box above the reply.

> [!NOTE]
> `llm-cc` automatically sets `ENABLE_LOCAL_WEB_FETCH=True`, `SEARXNG_QUERY_URL=http://127.0.0.1:<port>/search?q=QUERY`, and `BYPASS_WEB_SEARCH_EMBEDDING_AND_RETRIEVAL=True` so local SearXNG queries are never blocked by Open WebUI's SSRF filter.

---

### Service Logs (`~/.local/state/llm-cc/`)

All logs stream live inside `llm-cc` tabs and are persisted on disk:

| Log File | Service |
| :--- | :--- |
| `llama.log` | `llama-server` (single-model & Router Mode) |
| `webui.log` | Open WebUI |
| `whisper.log` | Whisper STT (`whisper-run` & proxy) |
| `tts.log` | Piper TTS (`tts-run` & `lingua`) |
| `searxng.log` | SearXNG Search |
| `custom_<id>.log` | User-defined custom services |

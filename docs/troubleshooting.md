# Troubleshooting & Diagnostics

## 1. Open WebUI shows extra models or `LLM: Stopped` while replies still arrive
* **Cause**: A system-wide `ollama.service` is running on port `11434`.
* **Fix**: Run `sudo systemctl stop ollama` when you want Open WebUI to use `llama-server` exclusively, then start your model or router in `llm-cc`.

## 2. Open WebUI ignores updated ports or service endpoints
* **Cause**: Open WebUI was started outside `llm-cc` or persisted older settings in `~/.local/share/open-webui/webui.db`.
* **Fix**: Start Open WebUI via `llm-cc`. `llm-cc` sets `ENABLE_PERSISTENT_CONFIG=False` and live `OPENAI_API_BASE_URL`, `AUDIO_TTS_*`, `AUDIO_STT_*`, and `SEARXNG_QUERY_URL` variables so `config.toml` always takes precedence.

## 3. Assistant replies in English after using Open WebUI Call Mode
* **Cause**: Open WebUI's interactive **Call** mode injects an English voice-assistant system prompt into that conversation thread.
* **Fix**: Use the standard **Microphone** icon in the message input box inside a normal chat thread.

## 4. Web Search is toggled on, but answers come from training data
* **Cause (Open WebUI v0.14+ Native Tool Calling)**: Starting with Open WebUI v0.14+, web search relies on **Native Function Calling** (the model invokes the built-in `search_web` tool) rather than the legacy prompt-based query generator. Models without native OpenAI-compatible tool-calling support in their `llama.cpp` chat template (such as **Gemma 3**) do not emit a `search_web` tool call and instead answer directly from their training weights—even when the **Web Search** toggle in the chat `+` menu is switched on.
* **Fix**:
  1. **Use a tool-calling-capable model** for web searches, such as **Qwen 3**, **Llama 3.1 / 3.3**, **Mistral / Devstral**, or **GPT-OSS**.
  2. **Ensure `--jinja` is enabled** in `llama-server` (`global_extra_args` in `config.toml` or `EXTRA_ARGS` in `model.conf`, enabled by default in `llm-cc`) so `llama-server` parses tool-call tokens properly.
  3. **Verify live search execution**:
     * In Open WebUI, open the **`+`** menu in the chat input bar and confirm **Web Search** is toggled on.
     * Watch the **SearXNG Search** log tab in `llm-cc`: when the model searches, an entry like `GET /search?q=...&format=json HTTP/1.1 200` appears immediately, and Open WebUI displays a collapsible **Searched X sites** box above the reply.
     * Note that `llm-cc` automatically sets `ENABLE_LOCAL_WEB_FETCH=True`, `SEARXNG_QUERY_URL=http://127.0.0.1:<port>/search?q=<query>`, and `BYPASS_WEB_SEARCH_EMBEDDING_AND_RETRIEVAL=True` so local SearXNG queries are never blocked by Open WebUI's SSRF filter.

## 5. High VRAM/GTT usage or Swap pressure
* **Fix**: Add `-ctk q8_0 -ctv q8_0` to `EXTRA_ARGS` in `model.conf` (or `global_extra_args` in `config.toml`) to halve KV-cache memory usage, and monitor the **Free** and **Swap** segments in the memory bar.

## 6. Service Logs
All logs are viewable live in `llm-cc` tabs and stored under `~/.local/state/llm-cc/` (`llama.log`, `webui.log`, `whisper.log`, `tts.log`, `searxng.log`).

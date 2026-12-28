# Troubleshooting & Diagnostics

## 1. Open WebUI shows extra models or `LLM: Stopped` while replies still arrive
* **Cause**: A system-wide `ollama.service` is running on port `11434`.
* **Fix**: Run `sudo systemctl stop ollama` when you want Open WebUI to use `llama-server` exclusively, then start your model or router in `llm-gui`.

## 2. Open WebUI ignores updated ports or service endpoints
* **Cause**: Open WebUI was started outside `llm-gui` or persisted older settings in `~/.local/share/open-webui/webui.db`.
* **Fix**: Start Open WebUI via `llm-gui`. `llm-gui` sets `ENABLE_PERSISTENT_CONFIG=False` and live `OPENAI_API_BASE_URL`, `AUDIO_TTS_*`, `AUDIO_STT_*`, and `SEARXNG_QUERY_URL` variables so `config.toml` always takes precedence.

## 3. Assistant replies in English after using Open WebUI Call Mode
* **Cause**: Open WebUI's interactive **Call** mode injects an English voice-assistant system prompt into that conversation thread.
* **Fix**: Use the standard **Microphone** icon in the message input box inside a normal chat thread.

## 4. Web Search is toggled on, but answers come from training data
* **Cause**: Open WebUI's query generator (`generate_queries`) skipped searching because the prompt looked answerable without live search, or embedding retrieval was active.
* **Fix**: Ask explicitly for live web results (e.g. *"Search the web for today's headlines"*). `llm-gui` sets `BYPASS_WEB_SEARCH_EMBEDDING_AND_RETRIEVAL=True` so SearXNG results are injected immediately without downloading Hugging Face embedding weights.

## 5. High VRAM/GTT usage or Swap pressure
* **Fix**: Add `-ctk q8_0 -ctv q8_0` to `EXTRA_ARGS` in `model.conf` (or `global_extra_args` in `config.toml`) to halve KV-cache memory usage, and monitor the **Free** and **Swap** segments in the memory bar.

## 6. Service Logs
All logs are viewable live in `llm-gui` tabs and stored under `~/.local/state/llm-ui/` (`llama.log`, `webui.log`, `whisper.log`, `tts.log`, `searxng.log`).

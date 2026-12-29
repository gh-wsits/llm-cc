# Contributing to LLM Control Center (`llm-cc`)

Thank you for your interest in contributing to **LLM Control Center (`llm-cc`)**!

## Development Setup

1. Clone the repository and link the files into `~/.local/bin` and `~/.local/share/llm-cc`:
   ```bash
   git clone https://github.com
   cd llm-cc
   ./install.sh --dev
   ```
2. Verify syntax before submitting changes:
   ```bash
   python3 -m py_compile bin/*.py bin/llm-cc bin/llm-tray bin/llm-config
   ```

## Reporting Issues

When reporting a bug, please include:
* Your Linux distribution, desktop environment (X11/Wayland), and GPU setup.
* Relevant log output from `~/.local/state/llm-cc/` (`llama.log`, `webui.log`, `whisper.log`, `tts.log`, `searxng.log`).

## Pull Requests & Licensing

* Keep changes focused and modular (`bin/` scripts, `ui/llm-cc.ui`, `docs/`).
* By submitting a pull request, you agree that your contributions will be licensed under the **GNU Affero General Public License v3.0 (AGPLv3)** (see [LICENSE](LICENSE)).

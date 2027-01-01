# Visual UI Tour

A complete visual walkthrough of **LLM Control Center (`llm-cc` v2.6.1)** and its integrated workflows.

---

## 1. Main Dashboard: Models, Memory & Companion Services

![LLM Control Center Main Window](screenshot.png)

| Area | Key Capabilities |
| :--- | :--- |
| **Header & Toolbar** | Live status badge (`Idle`, `Router`, or active model state), **Options…**, **Reload Config**, **Edit config.toml…**, and **Stop Backend** (with confirmation dialog keeping AI servers alive if desired). |
| **System Memory & Model KV Bars** | Separates **RAM** (blue), **VRAM/GTT** (purple, without double-counting AMD Unified Memory), **Free** memory, **OS Reserve**, and **Swap**—plus stacked per-model bars showing **Weights**, **Active KV Context**, **Free KV Cache**, and a one-click **Unload** button in Router Mode (`POST /models/unload`) to free memory selectively. |
| **Models, Actions (`⋮`) & `model.conf` Editor** | Browse `models_dir` with size, context length, Vision (`mmproj`) badge, and live status. Selecting any model shows parsed GGUF metadata + estimated VRAM/KV footprint and loads its `model.conf` fields. The **`⋮` action menu** provides **Download from Hugging Face…**, **Import from Local Folder…** (GGUF folders & Ollama manifests/blobs via symlink/hardlink/copy), **Auto-Tune Preset** (with diff preview), **Rename**, **Duplicate Profile** (0-byte GGUF symlink), and confirmed **Delete**. |
| **Llama-Server Control** | Launch on-demand multi-model routing (**Start Router**) or a dedicated single model (**Start Model**), and stop cleanly via **Stop Router** / **Stop Model**. |
| **Companion & Custom Services** | Compact table with status dots, ports, and always-visible **Launch**, **Install / Start / Stop**, and **Uninstall / Remove** controls—grouping user-defined services under **Custom Services**. |
| **Live Logs (Folder Tabs)** | Flush folder-style tabs ordered identically to **Companion Services** (`llama-server` first), streaming logs incrementally with **Clear** and **Jump to Bottom**. |

---

## 2. Local Model Management (`⋮` Menu) & Hardware Auto-Tune

| Model Action Menu & GGUF Metadata | Hardware-Aware Auto-Tune Preview |
| :---: | :---: |
| ![Model Action Menu and GGUF Metadata](model_menu.png) | ![Auto-Tune Preset Preview](auto_tune_preview.png) |

* **Unified Action Menu (`⋮`):** Download from Hugging Face, import from any local folder or Ollama `manifests`/`blobs` directory (via symlink, hardlink, or copy), duplicate profiles as 0-byte GGUF symlinks, rename, or delete with confirmation.
* **Native GGUF Header Inspection:** Displays parsed architecture, quantization, layer count, training max context, and estimated memory + KV cache footprint directly above `model.conf`.
* **Hardware-Tailored Auto-Tune:** Calculates optimal context length, KV-cache quantization (`-ctk`/`-ctv`), `--jinja`, and sampling thresholds for your machine's detected RAM/Unified Memory/VRAM—showing a side-by-side diff preview before applying (and optionally prompting before Single-Model launches).

---

## 4. Built-in Hugging Face GGUF Downloader

![Hugging Face GGUF Model Downloader](download_model.png)

* **Repository Lookup & Sortable Table:** Query any Hugging Face repository ID, sort `.gguf` files by selection, filename, or size, and see active HF token status.
* **Split-Shard Grouping & Vision Support:** Multi-part GGUF shards (`-00001-of-00002.gguf`) are auto-grouped together with optional `mmproj` Vision projectors.
* **Three-Tier Memory Check:** Compares the total download size against live free RAM/VRAM (`fits comfortably`, `tight — reduce ctx or offload`, or `exceeds free memory`) and generates `model.conf` automatically.

---

## 4. In-App Companion Service Installer & Dry-Run Uninstaller

![Companion Service Installer Dialog](service_installer.png)

* **Isolated Setup (`uv` or `venv`):** Click **Install** next to **Open WebUI**, **Whisper STT**, **Piper TTS**, or **SearXNG** to configure Python environments, Whisper models, or multi-language Piper voices without root/sudo.
* **Transparent Dry-Run Preview:** Every installation lists **Planned Changes on Your System** before execution and optionally starts the service right after setup.

![Companion Service Uninstaller Preview](uninstaller_preview.png)

* **Safe Removal with Exact Path Preview:** Clicking the trash icon previews every command and directory to be removed while protecting external binaries and letting you opt in before deleting user data or downloaded voices/models.

---

## 5. UI & Auth, Autostart, Themes & Custom Palette Editor

![Options — UI & Auth and Autostart](options_ui_autostart.png)

* **LAN Binding, Token Auth & Boot Autostart:** Configure `host`, `port`, and `token` under `[ui]`, and install or manage the user-space background service (`systemd --user`, `cron @reboot`, `launchd`, or XDG autostart) plus `loginctl enable-linger` directly from the UI.

![Options — Built-in Theme Selector](options_theme_editor.png)

* **13 Built-in Palettes + Live Custom Theme Editor (`[ui.custom_theme]`):** Choose **System (Auto)**, **Muted Dark (Subtle)**, **Muted Light (Subtle)**, **Catppuccin**, **Cool Grey Light**, **Dark**, **Dracula**, **Gruvbox**, **Light**, **Nord**, **Solarized**, or **Tokyo Night**. Editing any color, **Corner Radius (`0–14px`)**, or **Button Style (`Solid Accent` vs. `Subtle Tinted`)** automatically clones the active theme into **Custom** for live WYSIWYG tuning.

| Dark Mode (`Corner Radius 14px`, `Solid Accent`) | Light Mode (`Corner Radius 0px`, `Subtle Tinted`) |
| :---: | :---: |
| ![Dark Theme Customization](options_theme_dark.png) | ![Light Theme Customization](options_theme_light.png) |

---

## 6. Llama Server Defaults, Custom Services & Raw TOML Editor

| Llama Server Defaults & Router Settings | One-Click Custom Service Presets |
| :---: | :---: |
| ![Options — Llama Server](options_llama_settings.png) | ![Options — Custom Services](options_custom_services.png) |

* **Llama Server & Router Tuning:** Set global flags (`-fa on -ngl 99`), default context/sampling parameters, `router_models_max`, and `router_memory_margin_mib` with live hover parameter help and port-conflict validation.
* **Custom Service Presets:** Add **ComfyUI**, **Automatic1111**, **InvokeAI**, **LiteLLM**, or **MCP Proxy** templates in one click with automatic port and `--port` URL synchronization.

| Live-Validated `config.toml` Editor | Background Server Stop Confirmation |
| :---: | :---: |
| ![Edit config.toml with Live TOML Validation](config_editor.png) | ![Stop Backend Confirmation Dialog](server_stop_dialog.png) |

* **Raw `config.toml` Editor & Safe Shutdown:** Edit `config.toml` directly in the browser with instant `tomllib` syntax error reporting before saving, and stop the `llm-cc` UI server independently while keeping active AI inference backends running.

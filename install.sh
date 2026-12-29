#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
SHARE_DIR="$HOME/.local/share/llm-cc"
CONFIG_DIR="$HOME/.config/llm-cc"
STATE_DIR="$HOME/.local/state/llm-cc"
DESKTOP_FILE="$HOME/.local/share/applications/llm-cc.desktop"
ICON_FILE="$HOME/.local/share/icons/hicolor/scalable/apps/llm-cc.svg"

MODE="copy"
ACTION="install"
PURGE=0

for arg in "$@"; do
    case "$arg" in
        --dev) MODE="symlink" ;;
        --uninstall) ACTION="uninstall" ;;
        --purge) PURGE=1 ;;
        -h|--help)
            echo "Usage: ./install.sh [--dev] [--uninstall [--purge]]"
            echo "  (default)    Copy files into ~/.local/bin and ~/.local/share/llm-cc"
            echo "  --dev        Symlink repo files for live development"
            echo "  --uninstall  Remove binaries, desktop entry, icon, and share files (keeps config, models & services)"
            echo "  --purge      With --uninstall: also remove ~/.config/llm-cc and ~/.local/state/llm-cc"
            echo "               (Note: LLM models in ~/ai/models and companion services are never deleted)"
            echo "               (Companion services can be uninstalled inside the GUI unless managed by your system package manager)"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

uninstall_llm_cc() {
    echo "Uninstalling llm-cc..."
    pkill -x "llm-cc" 2>/dev/null || true
    pkill -x "llm-gui" 2>/dev/null || true
    pkill -x "llm-tray" 2>/dev/null || true

    for script in "$REPO_DIR"/bin/*; do
        [[ -f "$script" ]] || continue
        rm -f "$BIN_DIR/$(basename "$script")"
    done
    # Remove legacy or helper names if present
    rm -f "$BIN_DIR/llm-gui" "$BIN_DIR"/llm-installer*.py "$BIN_DIR/llm-uninstaller.py"
    rm -f "$HOME/.local/share/applications/llm-gui.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/llm-gui.svg"

    rm -rf "$SHARE_DIR"
    rm -f "$DESKTOP_FILE" "$ICON_FILE"

    if [[ "$PURGE" -eq 1 ]]; then
        rm -rf "$CONFIG_DIR" "$STATE_DIR"
        echo "  Removed config ($CONFIG_DIR) and state ($STATE_DIR)."
    else
        echo "  Kept config ($CONFIG_DIR) and models. Use --uninstall --purge to remove config/state."
    fi
    echo "Uninstall complete."
}

if [[ "$PURGE" -eq 1 && "$ACTION" != "uninstall" ]]; then
    echo "Error: --purge can only be used together with --uninstall." >&2
    exit 1
fi

if [[ "$ACTION" == "uninstall" ]]; then
    uninstall_llm_cc
    exit 0
fi

rm -f "$BIN_DIR/llm-gui" "$HOME/.local/share/applications/llm-gui.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/llm-gui.svg"
mkdir -p "$BIN_DIR" "$SHARE_DIR" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"

if [[ "$MODE" == "symlink" ]]; then
    echo "Installing llm-cc (development symlink mode)..."
else
    echo "Installing llm-cc..."
fi

install_item() {
    local src="$1"
    local dst="$2"
    local exec_flag="${3:-0}"
    rm -f "$dst"
    if [[ "$MODE" == "symlink" ]]; then
        ln -s "$src" "$dst"
    else
        cp "$src" "$dst"
        if [[ "$exec_flag" == "1" ]]; then chmod +x "$dst"; fi
    fi
}

install_item "$REPO_DIR/ui/llm-cc.ui" "$SHARE_DIR/llm-cc.ui" 0
install_item "$REPO_DIR/ui/llm-web.html" "$SHARE_DIR/llm-web.html" 0
install_item "$REPO_DIR/config/config.example.toml" "$SHARE_DIR/config.example.toml" 0
install_item "$REPO_DIR/docs/logo.svg" "$SHARE_DIR/logo.svg" 0
install_item "$REPO_DIR/docs/logo.svg" "$ICON_FILE" 0
install_item "$REPO_DIR/share/llm-cc.desktop" "$DESKTOP_FILE" 0

for script in "$REPO_DIR"/bin/*; do
    [[ -f "$script" ]] || continue
    name="$(basename "$script")"
    if [[ "$name" == *.py ]]; then
        install_item "$script" "$SHARE_DIR/$name" 0
    else
        install_item "$script" "$BIN_DIR/$name" 1
    fi
done

"$BIN_DIR/llm-config"
echo "Done! Launch with: llm-cc"

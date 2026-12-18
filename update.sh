#!/usr/bin/env bash
set -euo pipefail

DEMO_NAME="Multi VLM Demo"
DEMO_DIR_NAME="aries-multi-vlm-demo"

if [[ -n "${SUDO_USER-}" && "$SUDO_USER" != root ]]; then
  USER_NAME="$SUDO_USER"
  USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"
else
  USER_NAME="$(id -un)"
  USER_HOME="$HOME"
fi
APP_DIR="${APP_DIR:-$USER_HOME/$DEMO_DIR_NAME}"
cd "$APP_DIR"

run_as_user() {
  if [[ "$(id -u)" -eq 0 && "$USER_NAME" != root ]]; then sudo -H -u "$USER_NAME" "$@"; else "$@"; fi
}

configure_touchscreen() {
  # The exhibition touch panel is a TSTP MTouch USB device connected to the
  # CEX CX156 output. gsettings must run in the logged-in user's GNOME D-Bus
  # session; running it as root would configure root's unrelated dconf store.
  local user_id runtime_dir session_bus
  user_id="$(id -u "$USER_NAME")"
  runtime_dir="/run/user/$user_id"
  session_bus="unix:path=$runtime_dir/bus"
  if [[ ! -S "$runtime_dir/bus" ]] || ! command -v gsettings >/dev/null 2>&1; then
    echo "Touch mapping skipped: no active GNOME user session was found."
    return 0
  fi
  run_as_user env \
    XDG_RUNTIME_DIR="$runtime_dir" \
    DBUS_SESSION_BUS_ADDRESS="$session_bus" \
    gsettings set \
    "org.gnome.desktop.peripherals.touchscreen:/org/gnome/desktop/peripherals/touchscreens/eeef:2828/" \
    output "['CEX', 'CX156', '0x00000001']"
  echo "Configured TSTP MTouch (eeef:2828) for CEX CX156."
}

printf '\033[1;32m=========== %s ============\033[0m\n' "$DEMO_NAME"
sudo apt-get update
sudo apt-get install -y ca-certificates curl git ffmpeg build-essential linux-headers-"$(uname -r)"

sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://dl.mobilint.com/apt/gpg.pub -o /etc/apt/keyrings/mblt.asc
sudo chmod a+r /etc/apt/keyrings/mblt.asc
printf '%s\n' "deb [signed-by=/etc/apt/keyrings/mblt.asc] https://dl.mobilint.com/apt stable multiverse" |
  sudo tee /etc/apt/sources.list.d/mobilint.list >/dev/null
sudo apt-get update
sudo apt-get install -y mobilint-aries-driver mobilint-qb-runtime mobilint-cli

if [[ -d .git ]]; then run_as_user git pull --ff-only; fi

if ! command -v uv >/dev/null 2>&1; then
  run_as_user bash -c "curl -LsSf https://astral.sh/uv/install.sh | sh"
fi
if [[ -d "$USER_HOME/.local/bin" ]]; then export PATH="$USER_HOME/.local/bin:$PATH"; fi

echo "Downloading Multi-VLM assets from Hugging Face buckets..."
sudo UV_USER_HOME="$USER_HOME" bash ./download.sh

MODEL_ID="${VLLM_MODEL:-mobilint/Qwen3-VL-4B-Instruct-Batch16}"
HF_CACHE_DIR="$USER_HOME/.cache/huggingface"
HF_VENV_PYTHON="${HF_DOWNLOAD_VENV_DIR:-$APP_DIR/.hf_venv}/bin/python"
if [[ -x "$HF_VENV_PYTHON" ]]; then
  sudo install -d -o "$USER_NAME" -g "$(id -gn "$USER_NAME")" "$HF_CACHE_DIR"
  run_as_user "$HF_VENV_PYTHON" -c "from huggingface_hub import snapshot_download; snapshot_download('$MODEL_ID')"
fi

if ! command -v docker >/dev/null 2>&1; then
  sudo apt-get install -y docker.io docker-compose-plugin
  sudo systemctl enable --now docker
fi
if ! docker compose version >/dev/null 2>&1; then sudo apt-get install -y docker-compose-plugin; fi
if ! docker ps >/dev/null 2>&1; then sudo usermod -aG docker "$USER_NAME"; fi
if ! sudo docker network inspect mblt_int >/dev/null 2>&1; then sudo docker network create mblt_int >/dev/null; fi

# A running Vision instance may own the V4L2 device exclusively.
sudo docker compose stop backend_vision
bash ./prepare_feeders.sh

configure_touchscreen

echo "Building the three web services: frontend, backend_vlm, backend_vision"
sudo docker compose build
install_desktop_shortcuts() {
  # Same launchers as the other ARIES demos: one starts the servers, one stops them.
  # The browser is opened by the visitor, so there are no page shortcuts.
  local group apps icons
  group="$(id -gn "$USER_NAME")"
  apps="$USER_HOME/.local/share/applications"
  icons="$USER_HOME/.icons"
  sudo install -d -o "$USER_NAME" -g "$group" "$apps" "$icons"
  # Shortcuts from older releases that opened the pages in a kiosk browser.
  sudo rm -f "$apps/multi-vlm-touch.desktop" "$apps/multi-vlm-monitoring.desktop"
  sudo install -m 0644 -o "$USER_NAME" -g "$group" multi-vlm-demo.desktop multi-vlm-clear-demo.desktop "$apps/"
  sudo install -m 0644 -o "$USER_NAME" -g "$group" multi-vlm-demo.png clear-demo.png "$icons/"
  echo "Installed the Multi VLM and Clear Multi VLM desktop shortcuts."
}

install_desktop_shortcuts

echo "Update complete. Start it from the Multi VLM shortcut (or ./run.sh) and open http://<host>:3000 in a browser."

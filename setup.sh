#!/usr/bin/env bash
# =============================================================================
# IntelliLabel — Cross-Platform Setup Script
# Supports: Linux (Debian/Arch/Fedora), macOS, Windows (WSL / Git Bash)
# =============================================================================

set -e

BLUE='\033[0;34m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

log()    { echo -e "${BLUE}[SETUP]${NC} $*"; }
success(){ echo -e "${GREEN}[OK]${NC} $*"; }
warn()   { echo -e "${YELLOW}[WARN]${NC} $*"; }
error()  { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }

# Detect OS
OS="$(uname -s)"
case "$OS" in
  Linux*)   PLATFORM="linux" ;;
  Darwin*)  PLATFORM="macos" ;;
  CYGWIN*|MINGW*|MSYS*) PLATFORM="windows" ;;
  *)        error "Unsupported OS: $OS" ;;
esac
log "Detected platform: $PLATFORM"

# ---------------------------------------------------------------------------
# 1. System-level dependencies
# ---------------------------------------------------------------------------
install_system_deps_linux() {
  log "Installing system dependencies (Linux)..."
  if command -v apt-get &>/dev/null; then
    sudo apt-get update -y
    sudo apt-get install -y \
      curl wget git \
      build-essential pkg-config \
      libssl-dev libgtk-3-dev \
      libwebkit2gtk-4.1-dev \
      libayatana-appindicator3-dev \
      librsvg2-dev \
      libgl1 libglib2.0-0 \
      python3 python3-pip python3-venv \
      docker.io docker-compose-plugin
    sudo systemctl enable --now docker 2>/dev/null || true
    sudo usermod -aG docker "$USER" 2>/dev/null || true
  elif command -v pacman &>/dev/null; then
    sudo pacman -Syu --noconfirm \
      curl wget git base-devel \
      openssl gtk3 webkit2gtk \
      python python-pip \
      docker docker-compose
    sudo systemctl enable --now docker
    sudo usermod -aG docker "$USER" 2>/dev/null || true
  elif command -v dnf &>/dev/null; then
    sudo dnf install -y \
      curl wget git \
      gcc openssl-devel \
      gtk3-devel webkit2gtk4.1-devel \
      python3 python3-pip \
      docker docker-compose
    sudo systemctl enable --now docker
    sudo usermod -aG docker "$USER" 2>/dev/null || true
  else
    warn "Unknown Linux distro — skipping system package install. Install manually: curl, git, build-essential, python3, docker."
  fi
}

install_system_deps_macos() {
  log "Installing system dependencies (macOS)..."
  if ! command -v brew &>/dev/null; then
    log "Installing Homebrew..."
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  fi
  brew install curl git python@3.11 docker --quiet
  warn "Docker Desktop for Mac must be started manually: https://www.docker.com/products/docker-desktop/"
}

install_system_deps_windows() {
  log "Windows detected (WSL/Git Bash)."
  warn "Please ensure the following are installed manually on Windows:"
  warn "  • Docker Desktop: https://www.docker.com/products/docker-desktop/"
  warn "  • Python 3.11+:   https://www.python.org/downloads/"
  warn "  • Rust & Cargo:   https://rustup.rs/"
  warn "  • Node.js 18+:    https://nodejs.org/"
  warn "  • Git:            https://git-scm.com/"
}

case "$PLATFORM" in
  linux)   install_system_deps_linux ;;
  macos)   install_system_deps_macos ;;
  windows) install_system_deps_windows ;;
esac

# ---------------------------------------------------------------------------
# 2. Rust (required by Tauri)
# ---------------------------------------------------------------------------
if ! command -v rustc &>/dev/null; then
  log "Installing Rust via rustup..."
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  # Reload PATH for this session
  source "$HOME/.cargo/env"
else
  success "Rust already installed: $(rustc --version)"
fi

# Ensure PATH includes cargo
export PATH="$HOME/.cargo/bin:$PATH"

# ---------------------------------------------------------------------------
# 3. Node.js (v18+) via nvm
# ---------------------------------------------------------------------------
if ! command -v node &>/dev/null; then
  log "Installing Node.js via nvm..."
  curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
  export NVM_DIR="$HOME/.nvm"
  # shellcheck disable=SC1091
  [ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh"
  nvm install 20
  nvm use 20
else
  NODE_VER=$(node -v | sed 's/v//' | cut -d. -f1)
  if [ "$NODE_VER" -lt 18 ]; then
    warn "Node.js version $(node -v) is too old (need ≥18). Upgrading via nvm..."
    export NVM_DIR="$HOME/.nvm"
    [ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh"
    nvm install 20 && nvm use 20
  else
    success "Node.js already installed: $(node --version)"
  fi
fi

# ---------------------------------------------------------------------------
# 4. Python virtual environment + backend dependencies
# ---------------------------------------------------------------------------
log "Setting up Python virtual environment for the backend..."
cd "$(dirname "$0")"  # make sure we're at project root

VENV_DIR="backend/.venv"
if [ ! -d "$VENV_DIR" ]; then
  python3 -m venv "$VENV_DIR"
  success "Virtual environment created at $VENV_DIR"
else
  success "Virtual environment already exists at $VENV_DIR"
fi

# Activate and install
source "$VENV_DIR/bin/activate" 2>/dev/null || source "$VENV_DIR/Scripts/activate" 2>/dev/null
pip install --upgrade pip -q
pip install -r backend/requirements.txt
success "Python backend dependencies installed."
deactivate

# ---------------------------------------------------------------------------
# 5. Node.js frontend dependencies (root + src/)
# ---------------------------------------------------------------------------
log "Installing root Node.js packages..."
npm install

log "Installing Tauri CLI globally (if not present)..."
if ! command -v cargo-tauri &>/dev/null && ! npx tauri --version &>/dev/null 2>&1; then
  cargo install tauri-cli --version "^2.0.0-rc" --locked
fi

success "Frontend Node.js dependencies installed."

# ---------------------------------------------------------------------------
# 6. Verify Docker is running
# ---------------------------------------------------------------------------
if command -v docker &>/dev/null; then
  if docker info &>/dev/null; then
    success "Docker daemon is running."
  else
    warn "Docker is installed but not running. Start Docker before launching the app."
  fi
else
  warn "Docker not found. The backend container will not start without it."
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo ""
echo -e "${GREEN}======================================================${NC}"
echo -e "${GREEN}  IntelliLabel setup complete!${NC}"
echo -e "${GREEN}======================================================${NC}"
echo ""
echo -e "  Run  ${YELLOW}./launch.sh${NC}  to start the application."
echo ""

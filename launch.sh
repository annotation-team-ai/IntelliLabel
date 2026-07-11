#!/usr/bin/env bash
# =============================================================================
# IntelliLabel — Launch Script
# Starts the FastAPI backend (Docker) and the Tauri desktop app.
# Usage: ./launch.sh [--dev | --build]
#   --dev    (default) Run in development mode (hot-reload)
#   --build  Build and run the production Tauri bundle
# =============================================================================

set -e

BLUE='\033[0;34m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

log()    { echo -e "${BLUE}[LAUNCH]${NC} $*"; }
success(){ echo -e "${GREEN}[OK]${NC} $*"; }
warn()   { echo -e "${YELLOW}[WARN]${NC} $*"; }
error()  { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }

MODE="dev"
if [[ "${1:-}" == "--build" ]]; then
  MODE="build"
fi

# Move to project root (handle being called from any directory)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# ---------------------------------------------------------------------------
# Reload environment helpers (Rust + nvm) in case setup.sh was just run
# ---------------------------------------------------------------------------
export PATH="$HOME/.cargo/bin:$PATH"
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh" 2>/dev/null || true

# ---------------------------------------------------------------------------
# Pre-flight checks
# ---------------------------------------------------------------------------
log "Running pre-flight checks..."

command -v node   &>/dev/null || error "Node.js not found. Run ./setup.sh first."
command -v npm    &>/dev/null || error "npm not found. Run ./setup.sh first."
command -v rustc  &>/dev/null || error "Rust not found. Run ./setup.sh first."
command -v docker &>/dev/null || error "Docker not found. Run ./setup.sh first."

if ! docker info &>/dev/null; then
  error "Docker daemon is not running. Please start Docker and try again."
fi

success "All pre-flight checks passed."

# ---------------------------------------------------------------------------
# Step 1: Start FastAPI backend via Docker Compose
# ---------------------------------------------------------------------------
log "Starting FastAPI backend container..."

# Use modern 'docker compose' (v2) if available, fall back to 'docker-compose'
if docker compose version &>/dev/null 2>&1; then
  COMPOSE_CMD="docker compose"
else
  COMPOSE_CMD="docker-compose"
fi

$COMPOSE_CMD up --build -d
success "Backend container started on http://localhost:8000"

# Wait for the backend to become healthy (max 30s)
log "Waiting for backend to become healthy..."
RETRIES=15
until curl -sf http://localhost:8000/api/v1/health &>/dev/null || [ $RETRIES -eq 0 ]; do
  sleep 2
  RETRIES=$((RETRIES-1))
done

if curl -sf http://localhost:8000/api/v1/health &>/dev/null; then
  success "Backend is healthy!"
else
  warn "Backend did not respond within 30s — Tauri will still launch and retry."
fi

# ---------------------------------------------------------------------------
# Step 2: Ensure Node modules are installed
# ---------------------------------------------------------------------------
if [ ! -d "node_modules" ]; then
  log "Installing npm dependencies..."
  npm install
fi

# ---------------------------------------------------------------------------
# Step 3: Launch Tauri app
# ---------------------------------------------------------------------------
if [ "$MODE" == "build" ]; then
  log "Building Tauri production bundle..."
  npm run tauri build
  success "Production bundle built. Check src-tauri/target/release/bundle/"
else
  log "Launching IntelliLabel in development mode (hot-reload enabled)..."
  log "Press Ctrl+C to stop both the app and the backend container."

  # Run Tauri dev; trap Ctrl+C to also stop Docker
  cleanup() {
    echo ""
    log "Shutting down..."
    $COMPOSE_CMD down
    success "Backend container stopped."
    exit 0
  }
  trap cleanup SIGINT SIGTERM

  npm run tauri dev
fi

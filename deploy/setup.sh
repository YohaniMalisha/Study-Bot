#!/bin/bash
# Study Hunter — server setup script for Ubuntu 22.04 / 24.04
# Run once after creating your DigitalOcean droplet.
# Usage: bash setup.sh

set -e

echo ""
echo "╔══════════════════════════════════════╗"
echo "║   Study Hunter — Server Setup        ║"
echo "╚══════════════════════════════════════╝"
echo ""

# ── 1. System packages ────────────────────────────────────────────────────────
echo "→ Installing system packages..."
sudo apt-get update -q
sudo apt-get install -y --no-install-recommends \
    python3.11 python3.11-venv python3-pip \
    git curl build-essential ffmpeg \
    ufw

# ── 2. Install uv ─────────────────────────────────────────────────────────────
echo "→ Installing uv..."
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc

# ── 3. Clone repo ─────────────────────────────────────────────────────────────
echo ""
echo "→ What is your GitHub repo URL?"
echo "  (e.g. https://github.com/yourname/study-hunter.git)"
read -r REPO_URL

APP_DIR="$HOME/study-hunter"
if [ -d "$APP_DIR/.git" ]; then
    echo "→ Repo already cloned, pulling latest..."
    cd "$APP_DIR" && git pull
else
    git clone "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"

# ── 4. Install Python dependencies ───────────────────────────────────────────
echo "→ Installing Python dependencies (this may take a few minutes)..."
uv sync --no-dev

# ── 5. .env file ──────────────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo ""
    echo "┌─────────────────────────────────────────────────────────┐"
    echo "│  IMPORTANT: edit .env before starting the app           │"
    echo "│  Run:  nano .env                                        │"
    echo "│  Set:  GEMINI_API_KEY (or leave blank, users use Groq)  │"
    echo "│  Set:  DATA_DIR=/home/$(whoami)/study-hunter/data       │"
    echo "└─────────────────────────────────────────────────────────┘"
fi

# ── 6. Firewall ───────────────────────────────────────────────────────────────
echo "→ Configuring firewall..."
sudo ufw allow OpenSSH
sudo ufw allow 8501/tcp
sudo ufw --force enable

# ── 7. Systemd service ────────────────────────────────────────────────────────
echo "→ Installing systemd service..."
sed "s|__USER__|$(whoami)|g; s|__APP_DIR__|$APP_DIR|g" \
    "$APP_DIR/deploy/studyhunter.service.template" \
    | sudo tee /etc/systemd/system/studyhunter.service > /dev/null

sudo systemctl daemon-reload
sudo systemctl enable studyhunter

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Edit your .env:       nano $APP_DIR/.env"
echo "  2. Start the app:        sudo systemctl start studyhunter"
echo "  3. Check logs:           sudo journalctl -u studyhunter -f"
echo "  4. Open in browser:      http://$(curl -s ifconfig.me):8501"
echo ""

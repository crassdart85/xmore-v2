#!/bin/bash
# =============================================
# Xmore KSA — Deploy script
# Run as root on the DigitalOcean droplet (Ubuntu 24.04, Python 3.12):
#   sudo bash /home/xmore/xmore2/deploy/deploy-ksa.sh
#
# Optional overrides (environment variables):
#   APP_USER  user that owns the repo and runs the app (default: repo owner)
#   BRANCH    git branch to deploy (default: tadawul-analyst)
#   SKIP_PULL set to 1 to deploy the files already on disk
# =============================================
set -euo pipefail

# Everything lives inside main() so bash reads the whole file before running
# it. The git pull below can rewrite this very script while it runs.
main() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "Run this script as root (sudo bash $0)" >&2
        exit 1
    fi

    # Repo root = the folder above deploy/, wherever it was cloned
    # (on the droplet that is /home/xmore/xmore2).
    local REPO_DIR
    REPO_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
    local APP_USER="${APP_USER:-$(stat -c %U "$REPO_DIR")}"
    local BRANCH="${BRANCH:-tadawul-analyst}"
    local PORT=5050

    echo "=== Xmore KSA Deploy ==="
    echo "  Repo:   $REPO_DIR"
    echo "  User:   $APP_USER"
    echo "  Branch: $BRANCH"

    # 1. Pull latest code (as the repo owner, so git does not refuse with
    #    "dubious ownership" and files keep the right owner)
    echo "[1/7] Pulling latest code..."
    if [ "${SKIP_PULL:-0}" = "1" ]; then
        echo "  SKIP_PULL=1 — using files already on disk"
    else
        sudo -u "$APP_USER" git -C "$REPO_DIR" fetch origin "$BRANCH"
        sudo -u "$APP_USER" git -C "$REPO_DIR" checkout "$BRANCH"
        sudo -u "$APP_USER" git -C "$REPO_DIR" pull --ff-only origin "$BRANCH"
    fi

    # 2. System libraries WeasyPrint needs (PDF reports). Without libpango
    #    gunicorn crashes on import.
    echo "[2/7] Installing system libraries..."
    DEBIAN_FRONTEND=noninteractive apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
        python3-pip curl \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core

    # 3. Python dependencies, into the system Python the service uses.
    #    Ubuntu ships blinker as a Debian package pip cannot uninstall
    #    ("RECORD file not found"), so install pip's copy alongside it.
    echo "[3/7] Installing Python dependencies..."
    pip3 install --break-system-packages --ignore-installed -q blinker
    pip3 install --break-system-packages -q flask gunicorn weasyprint python-dotenv

    # 4. Data directories
    echo "[4/7] Setting up data directories..."
    sudo -u "$APP_USER" mkdir -p "$REPO_DIR/data/reports" "$REPO_DIR/data/pdfs"

    # 5. systemd service (paths and user filled in from this machine)
    echo "[5/7] Setting up systemd service..."
    sed -e "s#/home/xmore/xmore2#${REPO_DIR}#g" \
        -e "s#^User=.*#User=${APP_USER}#" \
        -e "s#^Group=.*#Group=${APP_USER}#" \
        "$REPO_DIR/deploy/xmore-ksa.service" > /etc/systemd/system/xmore-ksa.service
    systemctl daemon-reload
    systemctl enable xmore-ksa
    systemctl restart xmore-ksa

    # 6. Nginx: add /ksa to the site that is actually enabled
    echo "[6/7] Updating Nginx config..."
    setup_nginx "$PORT"

    # 7. Test. The app runs with SCRIPT_NAME=/ksa, so gunicorn only answers
    #    paths that start with /ksa.
    echo "[7/7] Testing..."
    local code="000" i
    for i in $(seq 1 15); do
        code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:${PORT}/ksa/" || true)
        [ "$code" = "200" ] && break
        sleep 1
    done
    if [ "$code" = "200" ]; then
        echo "  ✓ Flask app responding (HTTP $code)"
    else
        echo "  ✗ Flask app returned HTTP $code. Check: journalctl -u xmore-ksa -n 50"
        exit 1
    fi
    code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/ksa/ || true)
    if [ "$code" = "200" ]; then
        echo "  ✓ Nginx /ksa/ responding (HTTP $code)"
    else
        echo "  ✗ Nginx /ksa/ returned HTTP $code"
        exit 1
    fi

    echo ""
    echo "=== Deploy complete ==="
    echo "Landing page: http://164.92.160.88/ksa/"
    echo "Report archive: http://164.92.160.88/ksa/archive"
    echo "Stocks:        http://164.92.160.88/ksa/stocks"
    echo "API:           http://164.92.160.88/ksa/api/v1/market"
    echo ""
    echo "Next steps:"
    echo "  1. Set up Telegram bot (@BotFather) and add tokens to $REPO_DIR/.env"
    echo "  2. For X posting: pip3 install tweepy --break-system-packages, add X API keys to .env"
    echo "  3. Weekly report cron for $APP_USER (Thursday 16:00 Riyadh = 13:00 UTC):"
    echo "     0 13 * * 4 cd $REPO_DIR && python3 run_weekly.py >> $REPO_DIR/logs/cron.log 2>&1"
}

# Insert the /ksa proxy into the enabled Nginx site, once.
setup_nginx() {
    local port="$1"
    local site="" f real

    # The live site is whatever sites-enabled points at (on the droplet:
    # sites-enabled/xmore -> sites-available/xmore). Pick the one that has
    # the root "location /" block.
    for f in /etc/nginx/sites-enabled/*; do
        [ -e "$f" ] || continue
        real="$(readlink -f "$f")"
        if grep -qE '^[[:space:]]*location[[:space:]]+/[[:space:]]*\{' "$real"; then
            site="$real"
            break
        fi
    done
    if [ -z "$site" ]; then
        echo "  ✗ No enabled Nginx site with a 'location / {' block found in /etc/nginx/sites-enabled/"
        echo "    Add the block from deploy/xmore-ksa.nginx by hand."
        exit 1
    fi
    echo "  Live site file: $site"

    if grep -qE 'location[[:space:]]+/ksa/' "$site"; then
        echo "  /ksa/ location already present — skipping"
        if grep -qE "proxy_pass[[:space:]]+http://127\.0\.0\.1:${port}/;" "$site"; then
            echo "  ! Its proxy_pass ends with '/'. With SCRIPT_NAME=/ksa it must be"
            echo "    'proxy_pass http://127.0.0.1:${port};' (no trailing slash). Fix it by hand."
        fi
        return 0
    fi

    # Keep backups outside sites-enabled so Nginx never loads them
    local backup_dir=/etc/nginx/xmore-backups
    mkdir -p "$backup_dir"
    local backup
    backup="$backup_dir/$(basename "$site").$(date +%Y%m%d-%H%M%S).bak"
    cp -p "$site" "$backup"
    echo "  Backup: $backup"

    # Insert before the first "location / {" line, inside the same server {}
    local tmp
    tmp="$(mktemp)"
    awk -v port="$port" '
        !done && /^[[:space:]]*location[[:space:]]+\/[[:space:]]*\{/ {
            print "    # === Xmore KSA (Tadawul Weekly Analyst) ==="
            print "    location = /ksa {"
            print "        return 301 /ksa/;"
            print "    }"
            print ""
            print "    location /ksa/ {"
            print "        proxy_pass http://127.0.0.1:" port ";"
            print "        proxy_set_header Host $host;"
            print "        proxy_set_header X-Real-IP $remote_addr;"
            print "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;"
            print "        proxy_set_header X-Forwarded-Proto $scheme;"
            print "        proxy_set_header X-Forwarded-Prefix /ksa;"
            print "        proxy_read_timeout 60s;"
            print "    }"
            print ""
            done = 1
        }
        { print }
    ' "$site" > "$tmp"
    cat "$tmp" > "$site"   # keep the original file's owner and mode
    rm -f "$tmp"

    if nginx -t; then
        systemctl reload nginx
        echo "  ✓ Added /ksa proxy and reloaded Nginx"
    else
        echo "  ✗ Nginx config test failed — restoring backup"
        cp -p "$backup" "$site"
        nginx -t && systemctl reload nginx || true
        exit 1
    fi
}

main "$@"

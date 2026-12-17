#!/bin/bash
# =============================================
# Xmore KSA — Deploy script
# Run as root on the DigitalOcean droplet
# =============================================
set -e

echo "=== Xmore KSA Deploy ==="

# 1. Pull latest code
echo "[1/6] Pulling latest code..."
cd /home/xmore/xmore-v2
sudo -u xmore git fetch origin
sudo -u xmore git checkout tadawul-analyst
sudo -u xmore git pull origin tadawul-analyst

# 2. Install Python dependencies
echo "[2/6] Installing Python dependencies..."
pip3 install flask gunicorn --break-system-packages -q

# 3. Ensure reports directory exists
echo "[3/6] Setting up data directories..."
sudo -u xmore mkdir -p /home/xmore/xmore-v2/data/reports

# 4. Install systemd service
echo "[4/6] Setting up systemd service..."
cp /home/xmore/xmore-v2/deploy/xmore-ksa.service /etc/systemd/system/xmore-ksa.service
systemctl daemon-reload
systemctl enable xmore-ksa
systemctl restart xmore-ksa

# Wait for service to start
sleep 2
if systemctl is-active --quiet xmore-ksa; then
    echo "  ✓ xmore-ksa service is running"
else
    echo "  ✗ Service failed to start. Check: journalctl -u xmore-ksa -n 20"
    exit 1
fi

# 5. Update Nginx config
echo "[5/6] Updating Nginx config..."
# Back up existing config
cp /etc/nginx/sites-available/default /etc/nginx/sites-available/default.bak.$(date +%s) 2>/dev/null || true

# Check if /ksa location already exists
if grep -q "location /ksa" /etc/nginx/sites-available/default 2>/dev/null; then
    echo "  /ksa location already in Nginx config — skipping"
else
    # Insert the /ksa block before the existing root location
    # We'll add it as a separate config snippet
    cat >> /etc/nginx/sites-available/default << 'NGINX_BLOCK'

    # === Xmore KSA (Tadawul Weekly Analyst) ===
    location /ksa {
        rewrite ^/ksa$ /ksa/ permanent;
    }

    location /ksa/ {
        proxy_pass http://127.0.0.1:5050/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }
NGINX_BLOCK
    echo "  ✓ Added /ksa proxy to Nginx"
fi

# Test and reload Nginx
nginx -t 2>&1
if [ $? -eq 0 ]; then
    systemctl reload nginx
    echo "  ✓ Nginx reloaded"
else
    echo "  ✗ Nginx config test failed — check syntax"
    exit 1
fi

# 6. Test
echo "[6/6] Testing..."
sleep 1
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5050/)
if [ "$HTTP_CODE" = "200" ]; then
    echo "  ✓ Flask app responding (HTTP $HTTP_CODE)"
else
    echo "  ✗ Flask app returned HTTP $HTTP_CODE"
fi

echo ""
echo "=== Deploy complete ==="
echo "Landing page: http://164.92.160.88/ksa/"
echo "Report archive: http://164.92.160.88/ksa/archive"
echo ""
echo "Next: set up your Telegram bot, then run the weekly pipeline."

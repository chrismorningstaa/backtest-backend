#!/bin/bash
# EC2 User Data Script - Auto Setup on Launch
# This script runs automatically when the EC2 instance starts

set -e  # Exit on error

echo "=========================================="
echo "Starting Wallet Backtest Backend Setup"
echo "=========================================="

# Update system
echo "Updating system packages..."
apt-get update -y
apt-get upgrade -y

# Install Python 3 and pip
echo "Installing Python 3 and dependencies..."
apt-get install -y python3 python3-pip python3-venv git nginx

# Create app directory
echo "Creating application directory..."
mkdir -p /home/ubuntu/backend
cd /home/ubuntu/backend

# Clone your repository (UPDATE THIS WITH YOUR REPO URL)
# Option 1: If using GitHub
# echo "Cloning repository..."
# git clone https://github.com/YOUR_USERNAME/YOUR_REPO.git .

# Option 2: Create files directly (for now)
echo "Setting up application files..."

# Install Python dependencies
echo "Installing Python packages..."
pip3 install --upgrade pip
pip3 install flask flask-cors pandas numpy gunicorn

# Create systemd service
echo "Creating systemd service..."
cat > /etc/systemd/system/backtest-api.service << 'EOF'
[Unit]
Description=Wallet Backtest Flask API
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/backend
Environment="PATH=/usr/local/bin:/usr/bin:/bin"
ExecStart=/usr/bin/python3 api_server.py
Restart=always
RestartSec=3
StandardOutput=append:/var/log/backtest-api.log
StandardError=append:/var/log/backtest-api-error.log

[Install]
WantedBy=multi-user.target
EOF

# Configure Nginx
echo "Configuring Nginx..."
cat > /etc/nginx/sites-available/backtest-api << 'EOF'
server {
    listen 80;
    server_name _;

    client_max_body_size 200M;  # Allow large CSV uploads

    location / {
        proxy_pass http://localhost:5000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_cache_bypass $http_upgrade;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Very long timeout for backtests (2 hours)
        proxy_connect_timeout 7200s;
        proxy_send_timeout 7200s;
        proxy_read_timeout 7200s;
    }
}
EOF

# Enable Nginx site
ln -sf /etc/nginx/sites-available/backtest-api /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default

# Test Nginx config
nginx -t

# Create log directory
mkdir -p /var/log
touch /var/log/backtest-api.log
touch /var/log/backtest-api-error.log
chown ubuntu:ubuntu /var/log/backtest-api*.log

# Set proper permissions
chown -R ubuntu:ubuntu /home/ubuntu/backend

# Don't start services yet (wait for manual file upload)
echo "=========================================="
echo "Setup Complete!"
echo "=========================================="
echo "Next steps:"
echo "1. Upload your backend files to /home/ubuntu/backend/"
echo "2. Run: sudo systemctl start backtest-api"
echo "3. Run: sudo systemctl restart nginx"
echo "=========================================="
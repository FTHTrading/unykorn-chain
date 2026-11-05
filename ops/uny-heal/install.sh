#!/usr/bin/env bash
# install.sh  --  run ON unykorn-rail-01 as ubuntu, from the staging folder that holds
# uny_heal.py, uny-heal.service, uny-heal.timer and (optionally) uny-heal.env.
# Installs the self-repair timer. Touches no validator, key, database or Besu file.
# Remove with: sudo systemctl disable --now uny-heal.timer && sudo rm -rf /opt/uny-heal \
#   /etc/systemd/system/uny-heal.service /etc/systemd/system/uny-heal.timer /etc/uny-heal.env
set -eu
cd "$(dirname "$0")"
python3 -m py_compile uny_heal.py
sudo -n install -d -m 755 /opt/uny-heal
sudo -n install -m 755 uny_heal.py /opt/uny-heal/uny_heal.py
sudo -n install -m 644 uny-heal.service /etc/systemd/system/uny-heal.service
sudo -n install -m 644 uny-heal.timer /etc/systemd/system/uny-heal.timer
if [ -f uny-heal.env ]; then
  sudo -n install -m 600 -o root -g root uny-heal.env /etc/uny-heal.env
  rm -f uny-heal.env
fi
sudo -n systemctl daemon-reload
echo "--- dry run"
sudo -n python3 /opt/uny-heal/uny_heal.py --dry-run | head -30
sudo -n systemctl enable --now uny-heal.timer
sudo -n systemctl start uny-heal.service
echo "--- first run: $(systemctl show uny-heal.service -p Result --value)"
sudo -n journalctl -u uny-heal.service -n 4 --no-pager -o cat | cut -c1-300
systemctl list-timers --no-legend | grep uny-heal | cut -c1-110
sha256sum /opt/uny-heal/uny_heal.py | cut -c1-64

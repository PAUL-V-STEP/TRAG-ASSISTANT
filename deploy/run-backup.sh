#!/usr/bin/env bash
set -euo pipefail

was_active=0
if systemctl is-active --quiet trag-bot; then
    was_active=1
    systemctl stop trag-bot
fi

restore_service() {
    if [ "$was_active" -eq 1 ]; then
        systemctl start trag-bot
    fi
}
trap restore_service EXIT

sudo -u trag /opt/trag-assistant/.venv/bin/python /opt/trag-assistant/scripts/backup.py

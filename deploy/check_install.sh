#!/usr/bin/env bash
set -euo pipefail

printf '%s\n' '== trag-bot =='
systemctl is-active trag-bot
systemctl show trag-bot -p MemoryMax -p Restart -p User

printf '%s\n' '== Existing sites =='
curl -fsS -o /dev/null -w 'hwstud.ru HTTP %{http_code}\n' https://hwstud.ru/
curl -fsS -o /dev/null -w 'ai-and-hi.ru HTTP %{http_code}\n' https://ai-and-hi.ru/

printf '%s\n' '== Listening ports (must not contain a TRAG listener) =='
ss -ltnp

printf '%s\n' '== TRAG process memory =='
systemctl status trag-bot --no-pager

printf '%s\n' '== Caddy and ufw are only read, not modified =='
systemctl is-active caddy
sudo ufw status verbose

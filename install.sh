#!/bin/bash
# Install ai-daily: command link + systemd timer (daily 02:20). Needs a clone of the site at ~/tim-odonnell.github.io.
set -eu
REPO="$(cd "$(dirname "$0")" && pwd)"
[ -d ~/tim-odonnell.github.io/.git ] || gh repo clone tim-odonnell/tim-odonnell.github.io ~/tim-odonnell.github.io
chmod +x "$REPO"/bin/ai-daily
mkdir -p ~/.local/bin ~/.config/systemd/user ~/AI-Daily-Reports/data
ln -sfn "$REPO/bin/ai-daily" ~/.local/bin/ai-daily
cp "$REPO"/systemd/ai-daily.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now ai-daily.timer
echo "Installed. Next run: $(systemctl --user show ai-daily.timer -p NextElapseUSecRealtime --value)"

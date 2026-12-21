#!/bin/sh
# push the game + bot to vps2 and reimport
set -e
cd "$(dirname "$0")/.."
rsync -az --delete --exclude=.git --exclude=.godot --exclude='*.tmp' --exclude=/bot --exclude=/override.cfg --exclude='*.csproj.old*' ./ vps2:carpetbot/game/
rsync -az bot/bot.py vps2:carpetbot/bot.py
ssh vps2 'cd ~/carpetbot && ./godot --headless --path game --import >/dev/null 2>&1; echo deployed'

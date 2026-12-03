#!/bin/bash
# Download the claude.ai export listed in the newest manifest-*.json in this
# folder. The links open in your browser (they need your login and pass a
# Cloudflare check); the zips are then moved here and unpacked. The nightly
# update picks them up. Run from the "Fetch Claude export" desktop shortcut.
#
# If a vault-update.service is installed (the Obsidian vault's update job), it is
# started right away; it waits for export-ready.json, which import_export.py
# writes once every zip has arrived. Set VAULT_UPDATE_UNIT to use another name.

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR" || exit 1

if [ -f venv/bin/activate ]; then
    source venv/bin/activate
fi

if ! ls manifest-*.json >/dev/null 2>&1; then
    echo "No manifest-*.json in $PROJECT_DIR"
    echo
    echo "Request an export at claude.ai (Settings > Privacy > Export data), then save the"
    echo "manifest file from the email into this folder and run this again."
else
    newest="$(ls -t manifest-*.json | head -1)"
    age_hours=$(( ($(date +%s) - $(date -r "$newest" +%s)) / 3600 ))
    if [ "$age_hours" -ge 24 ]; then
        echo "Note: $newest is ${age_hours} hours old. Export links expire after 24 hours,"
        echo "so if the downloads fail, request a new export."
        echo
    fi
    if python3 import_export.py --fetch; then
        echo
        unit="${VAULT_UPDATE_UNIT:-vault-update.service}"
        if systemctl --user cat "$unit" >/dev/null 2>&1 \
                && systemctl --user start --no-block "$unit"; then
            echo "Done. The vault update has started in the background: it checks the export,"
            echo "extracts new chats during its batch hours, then refreshes the dashboard."
            echo "You'll get a notification at each step. You can close this window."
        else
            echo "Done. The dashboard will include this export after tonight's update."
        fi
    else
        echo
        echo "Fetching failed (see above)."
    fi
fi

echo
read -rp "Press Enter to close."

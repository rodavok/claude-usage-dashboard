#!/bin/bash
# Download the claude.ai export listed in the newest manifest-*.json in this
# folder. The links open in your browser (they need your login and pass a
# Cloudflare check); the zips are then moved here and unpacked. The nightly
# update picks them up. Run from the "Fetch Claude export" desktop shortcut.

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
        echo "Done. The dashboard will include this export after tonight's update."
    else
        echo
        echo "Fetching failed (see above)."
    fi
fi

echo
read -rp "Press Enter to close."

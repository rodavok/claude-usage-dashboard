#!/bin/bash
# Monthly reminder to request a claude.ai data export.
# Scheduled by systemd/claude-export-reminder.timer.

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
EXPORT_URL="https://claude.ai/settings/data-privacy-controls"
MESSAGE="Request a claude.ai export (Settings > Privacy > Export data). When the email arrives, \
save the manifest into $PROJECT_DIR and double-click \"Fetch Claude export\" on your desktop \
within 24 hours."

notify-send -a "Claude dashboard" -u critical "Time for your monthly Claude export" "$MESSAGE" 2>/dev/null || true

if [ -n "$CLAUDE_DASH_NTFY_TOPIC" ]; then
    curl -s -H "Title: Time for your monthly Claude export" -H "Tags: calendar" \
        -H "Click: $EXPORT_URL" -d "$MESSAGE" \
        "https://ntfy.sh/$CLAUDE_DASH_NTFY_TOPIC" > /dev/null || true
fi

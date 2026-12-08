#!/bin/bash
# Nightly dashboard update: re-reads Claude Code usage, re-analyzes the latest
# claude.ai export in this folder (if any), rebuilds dashboard.html, and
# exports the energy widget data. Scheduled by systemd/claude-dashboard.timer.
#
# Optional: set CLAUDE_DASH_NTFY_TOPIC (e.g. in ~/.profile) to also get the
# result as a phone notification via ntfy.sh. A desktop notification is always sent.

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_FILE="$PROJECT_DIR/update.log"

notify() {  # notify <title> <message> <priority> <tags>
    notify-send -a "Claude dashboard" "$1" "$2" 2>/dev/null || true
    if [ -n "$CLAUDE_DASH_NTFY_TOPIC" ]; then
        curl -s -H "Title: $1" -H "Priority: $3" -H "Tags: $4" -d "$2" \
            "https://ntfy.sh/$CLAUDE_DASH_NTFY_TOPIC" > /dev/null || true
    fi
}

log() { echo "$(date): $*" >> "$LOG_FILE"; }

if [ -f "$PROJECT_DIR/venv/bin/activate" ]; then
    source "$PROJECT_DIR/venv/bin/activate"
fi
cd "$PROJECT_DIR" || exit 1

log "Starting dashboard update..."

if ! python3 claude_code_analyzer.py >> "$LOG_FILE" 2>&1; then
    log "Claude Code analysis failed"
    notify "Dashboard update failed" "Claude Code analysis failed. Check $LOG_FILE" high warning
    exit 1
fi

# The claude.ai side only changes when a new export is fetched (fetch_export.sh);
# the analyzer re-assembles the zips here only when they're newer than conversations.json.
# Failure here must not stop the Claude Code side from updating.
# Chat topics come from the Obsidian vault when one is found ($CLAUDE_VAULT, or the
# "Obsidian Knowledge Network" folder next to this one); otherwise they are clustered.
VAULT="${CLAUDE_VAULT:-$PROJECT_DIR/../Obsidian Knowledge Network}"
if [ -f "$VAULT/Claude Vault/_meta/ledger.json" ] || [ -f "$VAULT/_meta/ledger.json" ]; then
    topic_args=(--vault "$VAULT")
    gen_args=(--vault "$VAULT")   # the Vault tab (coverage, notes, cost per note)
else
    topic_args=(--clusters 10)
    gen_args=()
fi

chat_note="no claude.ai export found"
if ls conversations-*.zip conversations.json >/dev/null 2>&1; then
    if python3 claude_conversation_dashboard.py "${topic_args[@]}" >> "$LOG_FILE" 2>&1; then
        chat_note="claude.ai export from $(date -r conversations.json +%b\ %-d)"
    else
        chat_note="claude.ai analysis FAILED, using previous data"
        log "WARNING - conversation analysis failed"
    fi
fi

if ! python3 dashboard_generator.py "${gen_args[@]}" >> "$LOG_FILE" 2>&1; then
    log "Dashboard generation failed"
    notify "Dashboard update failed" "Building dashboard.html failed. Check $LOG_FILE" high warning
    exit 1
fi

# Energy widget for frozenwhispers reads conversation_data.json, so run it after the chat analysis
python3 export_energy_widget.py >> "$LOG_FILE" 2>&1 || log "WARNING - energy widget export failed"

log "Dashboard updated ($chat_note)"
notify "Claude dashboard updated" "Claude Code data is current; $chat_note." default chart_with_upwards_trend

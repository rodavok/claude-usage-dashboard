# Claude Dashboard

Analyze your claude.ai chats and [Claude Code](https://claude.ai/code) sessions in one interactive dashboard showing topics, token consumption, and energy estimates.

## Scripts Overview

| Script | Purpose | Data Source |
|--------|---------|-------------|
| `claude_conversation_dashboard.py` | Analyze conversations by topic | claude.ai export zips in this folder |
| `import_export.py` | Unpack claude.ai export zips into flat JSON | `conversations-*.zip`, `projects-*.zip`, `light_metadata-*.zip` |
| `claude_code_analyzer.py` | Analyze per-project usage with energy estimates | `~/.claude/projects/` |
| `dashboard_generator.py` | Build the combined `dashboard.html` (`--vault` adds the Vault tab) | JSON from both analyzers, vault `_meta/` |
| `vault_topics.py` | Use an Obsidian vault's topics as the chat topics (`--vault`) | `_meta/` in the vault |
| `export_energy_widget.py` | Export the energy section as a widget | `conversation_data.json` |
| `run_claude_code_dashboard.sh` | Nightly update: both analyzers, dashboard, energy widget | - |
| `fetch_export.sh` | Download a new claude.ai export from its manifest | `manifest-*.json` in this folder |
| `remind_export.sh` | Monthly reminder to request an export | - |

## Installation

```bash
git clone https://github.com/rodavok/claude-usage-dashboard.git
cd claude-usage-dashboard

# Optional dependencies (for better topic classification)
pip install -r requirements.txt
```

## Keeping it up to date

Two systemd user timers (in `systemd/`) keep the dashboard current:

| Timer | When | What |
|-------|------|------|
| `claude-dashboard.timer` | Every day at 23:50 | Runs `run_claude_code_dashboard.sh`: re-reads Claude Code usage, re-analyzes the newest claude.ai export here, rebuilds `dashboard.html`, exports the energy widget |
| `claude-export-reminder.timer` | 1st of each month, 10:00 | Reminds you to request a claude.ai export |

Both are `Persistent`, so a run missed while the computer was off happens at the next login.
Results arrive as desktop notifications, plus phone notifications through ntfy.sh if
`CLAUDE_DASH_NTFY_TOPIC` is set in `~/.profile`. The log is `update.log`.

Claude Code data refreshes on its own. claude.ai has no export API, so each month:

1. Request an export on claude.ai (Settings -> Privacy -> Export data).
2. Save the `manifest-*.json` from the email into this folder.
3. Double-click **Fetch Claude export** on the desktop (or run `./fetch_export.sh`) within
   24 hours. It opens the download links in your browser and moves the zips here. That
   night's update includes the new export.

Once every zip is here, the fetch writes `export-ready.json` (each zip's size and SHA-256), so
anything processing the export can tell a complete download from a partial one. If the
Obsidian vault's `vault-update.service` is installed, `fetch_export.sh` also starts it: it
extracts the new chats into the vault, then starts `claude-dashboard.service` itself, so the
dashboard is current without waiting for 23:50.

Install the timers (once per computer):

```bash
systemctl --user link "$PWD"/systemd/*.service
systemctl --user enable --now "$PWD"/systemd/*.timer
```

The desktop shortcut is `~/Desktop/fetch-claude-export.desktop` (also in the app menu), which runs `fetch_export.sh` in a terminal.

## Conversation Dashboard

Analyzes your claude.ai conversations by topic distribution, message counts, and token usage.

### Getting your data

Request a data export from claude.ai (Settings -> Privacy -> Export data). The email
links to a `manifest-*.json` listing four zips:

| Zip | Contents |
|-----|----------|
| `conversations-000.zip`, `conversations-001.zip`, ... | `conversations.json`, split into parts |
| `projects-000.zip` | `projects/<uuid>.json`, one file per project |
| `light_metadata-000.zip` | `users.json`, `login_history.json` |

Download each zip from its manifest link **in your browser** - the URLs sit behind a
Cloudflare challenge and are single-use, so a script cannot fetch them - then drop all
four in this folder. The dashboard unpacks and merges them automatically, re-assembling
whenever the zips are newer than the merged `conversations.json`.

```bash
# NLP clustering for dynamic topic discovery (recommended)
python3 claude_conversation_dashboard.py --clusters 10 --visualize

# Using Claude API for topic classification
python3 claude_conversation_dashboard.py --llm --visualize

# Unpack the zips without analyzing
python3 import_export.py

# Download the zips from the newest manifest-*.json via your browser, then unpack
# (links expire 24h after the export is created; older zips go to previous_exports/)
python3 import_export.py --fetch

# Download only, into another folder (for example one synced to the machine that processes it)
python3 import_export.py --fetch --fetch-only --zip-dir ~/Sync/claude-export

# Use the topics from an Obsidian knowledge-network vault (see below)
python3 claude_conversation_dashboard.py --vault "~/Projects/Obsidian Knowledge Network" --visualize

# Custom paths (--path takes an export directory or a conversations.json)
python3 claude_conversation_dashboard.py \
  --path ~/Downloads/claude-export \
  --output my_data.json \
  --visualize
```

Topic clustering needs `scikit-learn` (`pip install -r requirements.txt`); without it
the conversation dashboard exits with an error rather than falling back.

**Output:** `conversation_data.json`, plus `dashboard.html` with `--visualize`

### Topics from an Obsidian vault

With `--vault <folder>` (or `CLAUDE_VAULT` set) the chat topics come from your knowledge-network
vault instead of clustering. The folder is the vault or the folder containing `Claude Vault/`.
The vault is only read, never written. The nightly script uses `$CLAUDE_VAULT`, or the
`Obsidian Knowledge Network` folder next to this one, when it exists.

- Chats the vault has processed (`_meta/ledger.json`, keyed by chat uuid) get the vault's own
  topics, named from `_meta/Topics list.md`. The first topic is the primary one that the
  charts group by; any others show as links between topics on the map.
- The rest are inferred: TF-IDF + logistic regression trained on the vault-labelled chats,
  using each chat's title and your own messages (not the raw JSON). A chat the model is not
  confident about goes to **Other** rather than a forced fit. The run prints a held-out
  accuracy check. At the default threshold it is about 80% right on the chats it keeps.
- `conversation_data.json` records each chat's `uuid`, all `topics`, `topic_src`
  (`vault` / `inferred` / `other`) and the vault `notes` it produced.

Needs `scikit-learn` (use the project `venv`). Without `--vault`, topics are clustered as before.

### Vault tab

`dashboard_generator.py --vault <folder>` (or `CLAUDE_VAULT`; the nightly script passes it when a
vault is found) reads `_meta/ledger.json` and `_meta/stats.json` again and adds a **Vault** tab. Without
a vault, or if the folder has no ledger, it prints a warning and builds the dashboard without the tab.
The vault is only read.

- **Coverage** (follows the range and topic focus): chats in the vault by ledger membership, how many
  are hidden or yielded no notes, and where topics came from. The reasons chats are *not* in the vault
  (before the cutoff, no reply, trivial) and how many are still waiting come from `stats.json`, so
  they cover the whole last export.
- **Notes in the vault**: totals by type, status and topic, from `stats.json`. Whole vault; the range doesn't apply.
- **Chat cost per note**: for each chat topic, the estimated cost of the chats the vault processed divided
  by the notes they fed. A note fed by several chats (or sessions) is split evenly between them. This is the
  cost of the original conversations, not of extraction (that is in the vault's run log). Notes fed by
  Claude Code sessions aren't attributed, because Code records here carry no ledger id.

Ledger fields it uses (full table in the vault tools' README): `topics`, `notes`, `hidden`, and `harness`
(entries that have it are sessions and are left out of chat coverage). `class`, `updated` and
`changed_upstream` aren't shown.

## Claude Code Analyzer

Analyzes per-project token usage with energy consumption estimates. Reads from `~/.claude/projects/`.

```bash
# Basic analysis
python3 claude_code_analyzer.py

# With visualization
python3 claude_code_analyzer.py --visualize

# Custom projects directory
python3 claude_code_analyzer.py --projects-dir ~/Projects --visualize

# Include a .claude folder copied from another computer
python3 claude_code_analyzer.py --extra-claude-dir /path/to/old/.claude --visualize
```

**Other computers:** Claude Code keeps session logs locally and doesn't sync them. Copy each machine's `~/.claude` into `claude folders/<any name>/` here and it's picked up automatically. Sessions are grouped by the `~/Projects/<name>` folder they ran in, so different usernames or paths on each machine don't matter, and duplicate sessions are only counted once. The folder is gitignored. Delete the copied `.credentials.json` files, since they hold login tokens.

**Deleted transcripts:** Claude Code deletes transcripts after `cleanupPeriodDays` (default 30). If a `.claude` folder has a `stats-cache.json`, the days it covers before that folder's earliest surviving transcript are added as daily totals under "Unattributed (stats cache)". Those tokens are real, but the cache has no project info, and the input/output/cache split is apportioned from each model's lifetime totals. Set `"cleanupPeriodDays": 99999` in `~/.claude/settings.json` to keep transcripts.

**Output:** `claude_code_data.json`, plus `dashboard.html` with `--visualize`

See `ENERGY_ESTIMATES.md` for details on energy calculation methodology.

## The dashboard

Both analyzers feed one page, `dashboard.html`. `--visualize` on either analyzer rebuilds
it from whichever data files exist, or rebuild it directly:

```bash
python3 dashboard_generator.py            # reads conversation_data.json + claude_code_data.json
python3 dashboard_generator.py --chat my_data.json --code other.json --output out.html
```

It's a single self-contained file with no network requests. Every number is recomputed
in the browser from the per-conversation records, so the controls in the filter bar
scope the whole page:

- **Sources**: toggle claude.ai chats and Claude Code sessions on and off
- **Range**: last 30 days, 90 days, 1 year, or everything
- **Measure**: conversations, tokens, cost, or energy, used by every chart
- **Focus**: click a chat topic or code project to narrow the page to it

The **Topic map** tab (next to Overview) draws topics and code projects as hubs, with each
conversation as a spoke. Hub size follows the measure, lines join topics that share a chat, and
spokes from chats the vault has not processed are fainter. Drag to pan, scroll to zoom, drag a hub
to move it, click a hub to focus the whole dashboard on it, and click a chat spoke to open it on
claude.ai. It respects the same source, range and measure controls.

Overview sections: totals with a chat/code split, activity over time (with a table view),
topic and project rankings, a daily activity calendar, a time-of-week heatmap, energy
equivalents, and a searchable, sortable list of every conversation. It follows the
system light/dark setting, and the Theme button overrides it.

## Ideas (not built)

Views that the conversation data could support but the dashboard doesn't show yet:

### Conversation Patterns
- **Peak usage hours** - What time of day you use Claude most
- **Day of week patterns** - Weekday vs weekend usage
- **Conversation length distribution** - Short vs long conversations
- **Session duration** - How long conversations typically last

### Topic Analysis
- **Topic transitions** - What topics follow each other
- **Topic depth** - Average complexity by message count
- **Topic recency** - How topics trend over time
- **Cross-topic conversations** - Multi-topic sessions

### Efficiency Metrics
- **Questions vs follow-ups** - Conversation effectiveness
- **Token efficiency** - Tokens per resolved query
- **Retry patterns** - Where regeneration is common
- **Context window usage** - Long context utilization

### Content Analysis
- **Code vs prose ratio** - Type of assistance requested
- **Tool usage patterns** - Which Claude features used most
- **Language detection** - Programming languages used
- **File types** - Types of files discussed/created

### Cost & Usage
- **Projected monthly cost** - Based on usage patterns
- **Peak cost days** - Highest token consumption
- **Topic cost ranking** - Most expensive topics
- **Efficiency trends** - Cost per conversation over time

## Extending the Analysis

To add custom metrics, modify `claude_conversation_dashboard.py`:

```python
# In the analyze() method, add:
self.stats['custom_metric'] = your_calculation()

# In generate_report(), display:
print(f"Custom Metric: {self.stats['custom_metric']}")
```

To add fields to the dashboard, add them to the records built in `dashboard_generator.py`
(`chat_records` / `code_records`), then render them in `dashboard_template.html`. Charts
are plain SVG/HTML drawn by the template's script, with no charting library.

## Dependencies

No dependencies required for basic usage (standard library only).

Optional (install via `pip install -r requirements.txt`):
- `scikit-learn` - For NLP-based topic clustering (recommended)
- `anthropic` - For LLM-based topic classification
  ```bash
  export ANTHROPIC_API_KEY=your_key
  ```

## Tips

1. **First run**: Use `--clusters 10` (fast, free, no API key)
2. **Better accuracy**: Use `--llm` flag with API key
3. **Large datasets**: Run without `--visualize` first to check stats
4. **Fewer/more topics**: Tune `--clusters N`

## Output Files

- `conversation_data.json` - Processed claude.ai data
- `claude_code_data.json` - Processed Claude Code data
- `dashboard.html` - Combined interactive dashboard (open in browser)

## Troubleshooting

**File not found error**: the claude.ai side needs an export in this folder (or `--path`), and the Claude Code side reads `~/.claude/projects/`:
```bash
ls conversations-*.zip conversations.json
ls ~/.claude/projects/
```

**Vault errors** (`No vault ledger at ...`): `--vault` must point at the vault or at the folder containing `Claude Vault/`, and `Claude Vault/_meta/ledger.json` must exist.

**Import errors**:
```bash
pip install -r requirements.txt   # scikit-learn is needed for --vault and --clusters
pip install anthropic             # only for --llm
```

**JSON parsing errors**:
- Check the export zips unpack cleanly: `python3 import_export.py`
- Script handles both dict and list formats
- If dates or message counts look wrong, check the field names in `extract_date()` and `count_messages()`

## Privacy Note

All analysis is local. The `--llm` flag sends conversation snippets (first 2000 chars) to Claude API for classification only.

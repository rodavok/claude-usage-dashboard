#!/usr/bin/env python3
"""
Dashboard Generator - builds one interactive HTML dashboard covering both
claude.ai chats (conversation_data.json) and Claude Code sessions
(claude_code_data.json). Either input may be missing; the page lets you
toggle each source on and off and recomputes every stat in the browser.
"""

import json
import os
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(SCRIPT_DIR, 'dashboard_template.html')

DEFAULT_CHAT_PATH = 'conversation_data.json'
DEFAULT_CODE_PATH = 'claude_code_data.json'
DEFAULT_OUTPUT_PATH = 'dashboard.html'


def load_json(path):
    if path and os.path.exists(path):
        with open(path, 'r') as f:
            return json.load(f)
    return None


def load_vault_info(vault_path):
    """Read the vault's `_meta/ledger.json` and `stats.json` (never written).

    Returns None, with a warning, when no vault is given or none is found, so the
    dashboard still builds without it. Otherwise:
      {'ledger': {uuid: entry} for claude.ai chats only (Claude Code session
                 entries have a `harness` field and are left out),
       'share': {uuid: this chat's share of the notes it fed},
       'meta': the subset of stats.json the page shows}
    """
    if not vault_path:
        return None
    import vault_topics
    vault = vault_topics.find_vault(vault_path)
    if vault is None:
        print(f"WARNING: no vault ledger at {vault_path}; building without vault data")
        return None
    with open(os.path.join(vault, '_meta', 'ledger.json'), encoding='utf-8') as f:
        full = json.load(f)
    ledger = {u: e for u, e in full.items() if not e.get('harness')}

    # A note fed by several entries (chats or sessions) is split evenly between
    # them, so a chat's share of a note is 1 / (number of entries that fed it).
    feeders = {}
    for e in full.values():
        for n in set(e.get('notes', [])):
            feeders[n] = feeders.get(n, 0) + 1
    share = {u: sum(1 / feeders[n] for n in set(e.get('notes', []))) for u, e in ledger.items()}

    stats = load_json(os.path.join(vault, '_meta', 'stats.json')) or {}
    export = stats.get('export', {})
    notes = stats.get('notes', {})
    names = vault_topics.load_vault(vault_path)['topics']  # slug -> display name
    # Which code projects connect to which chat topics, for the Topic map. A project
    # and a topic are linked when a note fed by one of the project's Claude Code
    # sessions is also tagged with that topic by some entry that fed it (a chat or a
    # session). Weight = how many notes they share. A multi-topic entry tags every
    # note it fed with all its topics, so this is a little generous.
    topic_notes, project_notes = {}, {}
    for e in full.values():
        for n in set(e.get('notes', [])):
            for t in e.get('topics', []):
                topic_notes.setdefault(t, set()).add(n)
            if e.get('harness') and e.get('project'):
                project_notes.setdefault(e['project'], set()).add(n)
    links = sorted(({'p': proj, 't': names.get(t, t.replace('-', ' ').title()), 'w': len(pn & tn)}
                    for proj, pn in project_notes.items() for t, tn in topic_notes.items() if pn & tn),
                   key=lambda l: (-l['w'], l['p'], l['t']))
    meta = {
        'links': links,
        'kept': export.get('kept'),
        'skipped': export.get('skipped', {}),
        'processed': stats.get('processed', {}).get('chats', len(ledger)),
        'notes': {
            'total': notes.get('total'),
            'by_type': notes.get('by_type', {}),
            'by_status': notes.get('by_status', {}),
            'by_topic': {names.get(t, t.replace('-', ' ').title()): n
                         for t, n in notes.get('by_topic', {}).items()},
        },
    }
    return {'ledger': ledger, 'share': share, 'meta': meta}


def chat_records(data, vault=None):
    """Flatten conversation_data.json into dashboard records."""
    ledger = vault['ledger'] if vault else {}
    for c in data.get('conversations', []):
        rec = {
            'src': 'chat',
            'title': c.get('title') or 'Untitled conversation',
            'group': c.get('topic') or 'Uncategorized',
            'date': c.get('date'),
            'ts': c.get('timestamp'),
            'n': 1,
            # Older data files predate the prompts field; chats alternate turns
            'prompts': c.get('prompts', (c.get('messages', 0) + 1) // 2),
            'tok': c.get('estimated_tokens', 0),
            'cost': round(c.get('estimated_cost', 0), 5),
            'wh': round(c.get('estimated_energy_wh', 0), 4),
            'tier': None,
            'model': None,
        }
        # Present when the topics came from an Obsidian vault (--vault)
        if c.get('uuid'):
            rec['id'] = c['uuid']
        if len(c.get('topics', [])) > 1:
            rec['topics'] = c['topics']
        if c.get('topic_src'):
            rec['tsrc'] = c['topic_src']
        if c.get('notes'):
            rec['notes'] = c['notes']
        if vault is not None:
            # The ledger is the one record of what the vault has processed
            entry = ledger.get(c.get('uuid'))
            rec['vin'] = 1 if entry else 0
            if entry:
                rec['nc'] = len(entry.get('notes', []))
                rec['ns'] = round(vault['share'].get(c['uuid'], 0), 4)
                if entry.get('hidden'):
                    rec['vh'] = 1
        yield rec


def code_records(data):
    """Flatten claude_code_data.json into dashboard records."""
    for c in data.get('conversations', []):
        tokens = c.get('tokens', {})
        is_subagent = c.get('is_subagent', False)
        yield {
            'src': 'code',
            'title': c.get('title') or 'Untitled session',
            'group': c.get('project') or 'Unknown project',
            'date': c.get('date'),
            'ts': c.get('timestamp'),
            # Subagent runs belong to a parent session; stats-cache days hold several
            'n': 0 if is_subagent else c.get('session_count', 1),
            'prompts': c.get('turns', 0),
            'tok': tokens.get('total', 0),
            'cr': tokens.get('cache_read', 0),
            'cost': round(c.get('cost_estimate', 0), 5),
            'wh': round(c.get('energy_wh', 0), 4),
            'tier': c.get('model_tier'),
            'model': c.get('primary_model'),
            'sub': is_subagent,
            'bf': c.get('is_backfill', False),
        }


def generate_dashboard(chat_path=DEFAULT_CHAT_PATH, code_path=DEFAULT_CODE_PATH,
                       output_path=DEFAULT_OUTPUT_PATH, vault_path=None):
    """Generate the combined HTML dashboard from whichever data files exist."""
    chat = load_json(chat_path)
    code = load_json(code_path)
    if chat is None and code is None:
        raise FileNotFoundError(
            f"No data found at {chat_path} or {code_path}. Run "
            "claude_conversation_dashboard.py or claude_code_analyzer.py first.")

    vault = load_vault_info(vault_path) if chat is not None else None
    records = []
    if chat is not None:
        records.extend(chat_records(chat, vault))
    if code is not None:
        records.extend(code_records(code))

    chat_tier = 'default'
    if chat is not None:
        chat_tier = chat.get('summary', {}).get('energy', {}).get('model_tier', 'default')

    payload = {
        'meta': {
            'generated': datetime.now().strftime('%b %-d, %Y %H:%M'),
            'chat_tier': 'Sonnet-equivalent default' if chat_tier == 'default' else chat_tier,
        },
        'records': records,
    }
    if vault is not None:
        payload['meta']['vault'] = vault['meta']

    with open(TEMPLATE_PATH, 'r') as f:
        template = f.read()
    # Escape "</" so titles containing "</script>" can't end the script block
    data_js = json.dumps(payload, separators=(',', ':')).replace('</', '<\\/')
    html = template.replace('/*__DATA__*/null', data_js, 1)

    with open(output_path, 'w') as f:
        f.write(html)

    sources = [name for name, d in (('chat', chat), ('code', code)) if d is not None]
    print(f"\nDashboard generated: {output_path} ({' + '.join(sources)}, {len(records):,} records)")
    print(f"Open in browser: file://{os.path.abspath(output_path)}")
    return output_path


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Build the combined Claude usage dashboard')
    parser.add_argument('--chat', default=DEFAULT_CHAT_PATH,
                        help=f'claude.ai data from claude_conversation_dashboard.py (default: {DEFAULT_CHAT_PATH})')
    parser.add_argument('--code', default=DEFAULT_CODE_PATH,
                        help=f'Claude Code data from claude_code_analyzer.py (default: {DEFAULT_CODE_PATH})')
    parser.add_argument('--output', default=DEFAULT_OUTPUT_PATH,
                        help=f'Output HTML file (default: {DEFAULT_OUTPUT_PATH})')
    parser.add_argument('--vault', default=os.environ.get('CLAUDE_VAULT'),
                        help='Obsidian knowledge-network vault (or its parent folder), read only. '
                             'Adds the Vault tab: coverage, notes and cost per note. '
                             'Default: $CLAUDE_VAULT; skipped with a warning if missing')
    args = parser.parse_args()

    generate_dashboard(args.chat, args.code, args.output, args.vault)

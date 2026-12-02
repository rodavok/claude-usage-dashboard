#!/usr/bin/env python3
"""
Use the topics from an Obsidian knowledge-network vault as the chat topics.

The vault (built by the sibling "Obsidian Knowledge Network" project) records
which topics each processed claude.ai chat belongs to in `_meta/ledger.json`
(keyed by chat uuid) and the topic display names in `_meta/Topics list.md`.
Chats the vault hasn't processed get a topic inferred from the vault-labelled
ones with a TF-IDF + logistic regression model over the chat title and your
own messages; low-confidence chats fall into "Other".

The vault is only read, never written.
"""

import json
import os
import re

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_predict, StratifiedKFold
    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

OTHER = 'Other'
MIN_CONFIDENCE = 0.33  # below this a chat is "Other" rather than a forced fit (~82% right above it)
MAX_HUMAN_CHARS = 3000  # per chat; keeps long pasted logs from dominating


def find_vault(path):
    """Resolve a vault path to the folder holding `_meta/ledger.json`, or None."""
    if not path:
        return None
    path = os.path.expanduser(path)
    for cand in (path, os.path.join(path, 'Claude Vault')):
        if os.path.exists(os.path.join(cand, '_meta', 'ledger.json')):
            return cand
    return None


def load_vault(path):
    """Return {'topics': {slug: name}, 'chats': {uuid: {...}}} from a vault folder."""
    vault = find_vault(path)
    if vault is None:
        raise FileNotFoundError(
            f"No vault ledger at {path} (expected _meta/ledger.json there or in "
            "'Claude Vault/').")

    names = {}
    topics_md = os.path.join(vault, '_meta', 'Topics list.md')
    if os.path.exists(topics_md):
        with open(topics_md, encoding='utf-8') as f:
            for line in f:
                m = re.match(r'\|\s*`([^`]+)`\s*\|\s*(.+?)\s*\|\s*$', line)
                if m:
                    names[m.group(1)] = m.group(2)

    with open(os.path.join(vault, '_meta', 'ledger.json'), encoding='utf-8') as f:
        ledger = json.load(f)

    chats = {}
    for uuid, entry in ledger.items():
        topics = [names.get(t, t.replace('-', ' ').title()) for t in entry.get('topics', [])]
        if not topics:
            continue
        chats[uuid] = {'topics': topics, 'notes': entry.get('notes', [])}
    return {'path': vault, 'topics': names, 'chats': chats}


def topic_text(conv):
    """Title plus what *you* wrote. Skips the raw JSON, tool output and replies,
    which is what produced junk cluster labels like 'Nthe' and 'Uuid Sender'."""
    parts = [str(conv.get('name') or '')] * 3  # the title is the cleanest signal
    total = 0
    for m in conv.get('chat_messages', []) or []:
        if m.get('sender') != 'human':
            continue
        text = m.get('text') or ''
        if not isinstance(text, str):
            continue
        parts.append(text[:MAX_HUMAN_CHARS - total])
        total += len(text)
        if total >= MAX_HUMAN_CHARS:
            break
    text = ' '.join(parts)
    text = re.sub(r'https?://\S+', ' ', text)
    text = re.sub(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', ' ', text, flags=re.I)
    return re.sub(r'\s+', ' ', text).strip()


def _vectorizer():
    return TfidfVectorizer(stop_words='english', ngram_range=(1, 2), min_df=2,
                           max_df=0.7, sublinear_tf=True,
                           token_pattern=r'\b[a-zA-Z][a-zA-Z+#.]{2,}\b')


def assign_topics(conversations, vault, min_confidence=MIN_CONFIDENCE):
    """Return (assignments, report).

    assignments[i] = {'topic': primary, 'topics': [all], 'src': 'vault'|'inferred'|'other',
                      'notes': [...]}  in the same order as `conversations`.
    """
    if not HAS_SKLEARN:
        raise RuntimeError("Vault topics need scikit-learn: pip install -r requirements.txt")

    chats = vault['chats']
    texts = [topic_text(c) for c in conversations]
    labelled = [i for i, c in enumerate(conversations) if c.get('uuid') in chats]
    if len(labelled) < 50:
        raise RuntimeError(
            f"Only {len(labelled)} of your chats are in the vault ledger; need at least 50 "
            "to infer topics for the rest. Is --vault pointing at the right vault?")

    y = [chats[conversations[i]['uuid']]['topics'][0] for i in labelled]
    vec = _vectorizer()
    X = vec.fit_transform([texts[i] for i in labelled])
    clf = LogisticRegression(max_iter=2000, C=30.0, class_weight='balanced')

    # Held-out check so the user can see how far to trust the inferred topics
    report = {'labelled': len(labelled), 'total': len(conversations)}
    counts = {t: y.count(t) for t in set(y)}
    folds = min(5, min(counts.values()))
    if folds >= 2:
        proba = cross_val_predict(clf, X, y, cv=StratifiedKFold(folds, shuffle=True, random_state=0),
                                  method='predict_proba')
        classes = sorted(set(y))
        pred = [classes[p.argmax()] for p in proba]
        conf = [p.max() for p in proba]
        kept = [(a, b) for a, b, c in zip(pred, y, conf) if c >= min_confidence]
        report['cv_accuracy_all'] = sum(a == b for a, b in zip(pred, y)) / len(y)
        report['cv_accuracy_confident'] = (sum(a == b for a, b in kept) / len(kept)) if kept else 0
        report['cv_confident_share'] = len(kept) / len(y)

    clf.fit(X, y)
    out = [None] * len(conversations)
    labelled_set = set(labelled)
    rest = [i for i in range(len(conversations)) if i not in labelled_set]
    if rest:
        P = clf.predict_proba(vec.transform([texts[i] for i in rest]))
    for i in labelled:
        entry = chats[conversations[i]['uuid']]
        out[i] = {'topic': entry['topics'][0], 'topics': entry['topics'], 'src': 'vault',
                  'notes': entry['notes']}
    inferred = other = 0
    for row, i in zip(P if rest else [], rest):
        j = row.argmax()
        if texts[i] and row[j] >= min_confidence:
            out[i] = {'topic': str(clf.classes_[j]), 'topics': [str(clf.classes_[j])], 'src': 'inferred', 'notes': []}
            inferred += 1
        else:
            out[i] = {'topic': OTHER, 'topics': [OTHER], 'src': 'other', 'notes': []}
            other += 1
    report.update({'vault': len(labelled), 'inferred': inferred, 'other': other})
    return out, report

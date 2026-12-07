"""Parliamentary status of Spanish decree-laws, from the BOE alone (issue #32).

A Real Decreto-ley is in force from publication, but the Congress must validate (convalidación) or repeal
(derogación) it within 30 days of its promulgation (Constitution, art. 86). The BOE publishes each decision as a
Congress resolution «…por la que se ordena la publicación del Acuerdo de convalidación del Real Decreto-ley N/YYYY».
Those resolutions are linked here to their decree-law instead of being shown as acts of their own. No LLM.
"""
import re

import db

DECREE_TYPE = 'Real Decreto-ley'
DECREE = re.compile(r'^real decreto-ley (\d+)/(\d{4})\b', re.I)
# A few words may sit between the decision and the decree: «Acuerdo de convalidación y tramitación como proyecto de
# ley del Real Decreto-ley…». Not across a full stop, so one sentence never borrows another's decree.
DECISION = re.compile(r'acuerdo de (convalidación|derogación)\b[^.]{0,80}? del real decreto-ley (\d+)/(\d{4})\b', re.I)
KINDS = {'convalidación': 'validated', 'derogación': 'repealed'}


def _key(m, first):
    """(number, year) as ints: «Real Decreto-ley 03/2026» and «3/2026» are the same decree."""
    return int(m.group(first)), int(m.group(first + 1))


def _decisions(c):
    """{(number, year): [decision, …]} from every Congress resolution on a decree-law in the BOE."""
    like = 'ilike' if db.is_pg() else 'like'       # a coarse prefilter; the regex below decides, case-insensitive
    rows = db._all(c, "select id, title, pub_date, url_html from acts where source='boe' and act_type='Resolución' "
                      f'and title {like} ?', ('%Decreto-ley%',))
    out = {}
    for r in rows:
        m = DECISION.search(r['title'] or '')
        if m:
            out.setdefault(_key(m, 2), []).append(dict(kind=KINDS[m.group(1).lower()], id=r['id'],
                                                       date=r['pub_date'], url=r['url_html'] or None))
    for events in out.values():
        events.sort(key=lambda e: e['date'] or '')
    return out


def _decrees(c):
    rows = db._all(c, "select id, title from acts where source='boe' and act_type=?", (DECREE_TYPE,))
    return {_key(m, 1): r['id'] for r in rows for m in [DECREE.match(r['title'] or '')] if m}


def status(events):
    """'repealed' or 'validated' after the Congress decided; 'pending' if no decision has been read yet (it may
    exist in a gazette not synced, so the page says «none found», not «not voted»)."""
    kinds = {e['kind'] for e in events}
    return 'repealed' if 'repealed' in kinds else 'validated' if 'validated' in kinds else 'pending'


def annotate(acts):
    """Adds `decree_law` to BOE decree-laws ({state, events}) and to the Congress resolutions on them
    ({decision, of}: the decree's id, None if that decree was not read). Two queries at most, whatever the count."""
    boe = [a for a in acts if a.get('source') == 'boe']
    decrees = [(a, DECREE.match(a.get('title') or '')) for a in boe if a.get('act_type') == DECREE_TYPE]
    rulings = [(a, DECISION.search(a.get('title') or '')) for a in boe if a.get('act_type') == 'Resolución']
    decrees, rulings = [(a, m) for a, m in decrees if m], [(a, m) for a, m in rulings if m]
    if not decrees and not rulings:
        return acts
    with db.connect() as c:
        found = _decisions(c) if decrees else {}
        ids = _decrees(c) if rulings else {}
    for a, m in decrees:
        events = found.get(_key(m, 1), [])
        a['decree_law'] = dict(state=status(events), events=events)
    for a, m in rulings:
        a['decree_law'] = dict(decision=KINDS[m.group(1).lower()], of=ids.get(_key(m, 2)))
    return acts

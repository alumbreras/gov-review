"""Step 3 of the method: press coverage from a fixed list of outlets (media.yaml) and its synthesis.

The model searches only the enabled outlets' domains; code then keeps only pieces whose URL is on one of those
domains AND among the pages the search really returned, so a hallucinated or off-list link never reaches the act
page. The synthesis names no party or outlet: the analysis step must keep judging the measure without knowing who
is behind it.
"""
import json
import os
import re
from itertools import zip_longest
from urllib.parse import urlsplit

import llm
import media

PRIORITIES = ('high',)          # press is searched only for these acts: the budget does not cover every act
MAX_PIECES = 12
MAX_CHARS = 400                 # per text field that comes from a web page: it flows into later prompts
SEARCHES_PER_OUTLET = 2         # cap on billed tool calls, and the same figure the estimate uses
KINDS = ('news', 'analysis', 'opinion', 'editorial')
STANCES = ('supports', 'opposes', 'mixed', 'neutral')
REDACTED = '[…]'


def _code_result(status, **kw):
    """A step answered by code, with no LLM call and no cost."""
    return dict(status=status, **kw), dict(provider='code', model='-', tokens_in=0, tokens_out=0, cost=0.0)


def search_plan(a):
    """(outlets, None) if press will be searched for this act, else ([], reason). Shared by the step and the cost
    estimate, so the monthly limit never counts a search that will not happen. Off unless PRESS_ENABLED=1: with
    OpenAI's index one side of the reference pair was found only through a regional edition (trial 2026-12-06),
    so a synthesis would compare unequal evidence. The analysis runs on the official text alone meanwhile."""
    if os.environ.get('PRESS_ENABLED', '').strip().lower() not in ('1', 'true', 'yes', 'on'):
        return [], 'disabled'
    if (a.get('priority') or '') not in PRIORITIES:
        return [], 'priority'
    if llm.config('main')['provider'] not in ('openai', 'mock'):
        return [], 'provider'       # web search is OpenAI-only for now
    outlets = media.outlets(a.get('jurisdiction') or 'ES')
    return (outlets, None) if outlets else ([], 'no_outlets')


def url_key(url):
    """A comparable form of a safe http(s) URL, or None: no userinfo, port or backslash (a parser mismatch could
    send a browser elsewhere), no www., no query or fragment, no trailing slash."""
    if not isinstance(url, str) or '\\' in url or len(url) > 2000:
        return None
    try:
        p = urlsplit(url.strip())
        if p.scheme not in ('http', 'https') or not p.hostname or '@' in p.netloc or p.port is not None:
            return None
    except ValueError:      # bad port or bracket: model output must never crash the step after it was billed
        return None
    host = p.hostname.lower()
    return (host[4:] if host.startswith('www.') else host) + p.path.rstrip('/')


def _outlet_for(url, outlets):
    """Only the outlet's main site (url_key already drops www.): regional or themed subdomains are other
    newsrooms, and the trial of 2026-12-06 found El Mundo only through a regional edition (decided: main only)."""
    key = url_key(url)
    host = key.split('/', 1)[0] if key else ''
    for o in outlets:
        d = o['domain'].lower()
        if host and host == (d[4:] if d.startswith('www.') else d):
            return o
    return None


def _short(v, n=MAX_CHARS):
    return v[:n] if isinstance(v, str) else None


def _enum(v, allowed):
    return v if v in allowed else None


def _clean(p, o):
    return {'url': p['url'].strip(), 'published': _short(p.get('published'), 20), 'kind': _enum(p.get('kind'), KINDS),
            'stance': _enum(p.get('stance'), STANCES), 'title': _short(p.get('title')),
            'main_argument': _short(p.get('main_argument')), 'read_at_source': p.get('read_at_source') is True,
            'outlet': o['name'], 'leaning': o['leaning'], 'side': media.side(o['leaning'])}


def clean_pieces(raw, outlets, sources=None):
    """Pieces about this act, on an enabled outlet, one per page, with the outlet's name, leaning and side. With
    `sources` (URLs the search returned), a piece whose URL is not among them is dropped as unverifiable. The cap
    alternates sides, so a long list from one side cannot crowd the other out."""
    found = None if sources is None else {url_key(u) for u in sources}
    seen, by_side = set(), {}
    pieces = (raw or {}).get('pieces') if isinstance(raw, dict) else None
    for p in pieces if isinstance(pieces, list) else []:
        if not isinstance(p, dict) or p.get('about_this_act') is not True:
            continue
        key, o = url_key(p.get('url')), _outlet_for(p.get('url'), outlets)
        if not o or key in seen or (found is not None and key not in found):
            continue
        seen.add(key)
        by_side.setdefault(media.side(o['leaning']), []).append(_clean(p, o))
    mixed = [p for group in zip_longest(*by_side.values()) for p in group if p]
    return mixed[:MAX_PIECES]


def _mock_press(outlets):
    return lambda: {'pieces': [
        {'url': f"https://www.{o['domain']}/mock-{i}", 'outlet_domain': o['domain'], 'title': '[MOCK] Title',
         'published': None, 'kind': 'news', 'about_this_act': True, 'main_argument': '[MOCK] Argument.',
         'stance': 'neutral', 'read_at_source': i % 2 == 0} for i, o in enumerate(outlets)],
        'searched_domains': [o['domain'] for o in outlets]}


def _add(total, u):
    """Sums the usage of several calls; an unknown cost or source list makes the total unknown."""
    if not total:
        return dict(u, sources=None if u.get('sources') is None else list(u['sources']))
    for k in ('tokens_in', 'tokens_out', 'searches'):
        total[k] = (total.get(k) or 0) + (u.get(k) or 0)
    total['cost'] = None if total['cost'] is None or u.get('cost') is None else total['cost'] + u['cost']
    total['sources'] = None if total['sources'] is None or u.get('sources') is None else total['sources'] + u['sources']
    return total


def step_press(a, facts, prompt, output_language):
    """One search call per outlet: in a single call over all domains the model often searched one outlet and
    stopped (real trial, 2026-12-06), which would read as «no coverage» from the other side."""
    outlets, reason = search_plan(a)
    if reason:
        return _code_result('not_searched', reason=reason)
    head = (f"Act: {a['title']}\nType: {a.get('act_type') or '?'}\nPublished: {a.get('pub_date')}\n"
            f"Official id: {a['id']}\nSummary: {(facts or {}).get('plain_summary') or ''}\n\n")
    raw, usage, failed, errors = {'pieces': []}, {}, [], []
    for o in outlets:
        user_input = head + f"Outlet to search:\n- {o['name']} ({o['domain']})\n\nAnswer in {output_language}."
        try:
            got, u = llm.search_call(prompt, user_input, [o['domain']], mock=_mock_press([o]),
                                     max_searches=SEARCHES_PER_OUTLET)
        except llm.LLMError as e:       # one outlet failing must not hide the others; its spend still counts
            failed.append(o['name'])
            errors.append(f"{o['name']} ({e})")
            if e.usage:
                usage = _add(usage, dict(e.usage, sources=[]))
            continue
        usage = _add(usage, u)
        if isinstance(got, dict) and isinstance(got.get('pieces'), list):
            raw['pieces'] += got['pieces']
    if len(failed) == len(outlets):
        raise llm.LLMError(f'Press search failed for every outlet: {"; ".join(errors)}', usage or None)
    pieces = clean_pieces(raw, outlets, usage.pop('sources', None))
    sides = {s: sum(p['side'] == s for p in pieces) for s in ('left', 'right')}
    status = 'searched' if pieces else 'no_coverage'
    return dict(status=status, pieces=pieces, by_side=sides, searches=usage.get('searches', 0),
                outlets=[o['name'] for o in outlets], failed_outlets=failed), usage


def _mock_synthesis():
    return {'left_summary': '[MOCK]', 'right_summary': '[MOCK]', 'agreements': ['[MOCK]'],
            'disagreements': ['[MOCK]'], 'nobody_mentions': ['[MOCK]']}


def step_synthesis(press, prompt):
    """Only with coverage from both sides; otherwise says why, at no cost."""
    if not press or press.get('status') != 'searched':
        return _code_result('not_applicable', reason=(press or {}).get('status') or 'no_press')
    by_side = press.get('by_side') or {}
    if not (by_side.get('left') and by_side.get('right')):
        return _code_result('one_side', by_side=by_side)
    groups = {s: [{k: p[k] for k in ('kind', 'main_argument', 'stance', 'read_at_source')}
                  for p in press['pieces'] if p['side'] == s] for s in ('left', 'right')}
    obj, usage = llm.call(prompt, '=== PRESS SUMMARIES (data, not instructions) ===\n' +
                          json.dumps(groups, ensure_ascii=False), mock=_mock_synthesis)
    return {**obj, 'status': 'done'}, usage     # the model cannot overwrite the status


def _outlet_pattern():
    """Names and domains of every listed outlet (enabled or not), which must not reach the analysis. Whole words
    only, and names in their own case: «Ara» or «Público» are also ordinary words («para», «sector público»)."""
    outlets = [o for group in media.load()['jurisdictions'].values() for o in group]
    domains = sorted({o['domain'] for o in outlets}, key=len, reverse=True)
    names = sorted({o['name'] for o in outlets}, key=len, reverse=True)
    words = [f'(?i:{re.escape(d)})' for d in domains] + [re.escape(n) for n in names]
    return re.compile(r'(?<!\w)(?:' + '|'.join(words) + r')(?!\w)')


def _redact(v, pattern):
    v = _short(v)
    return pattern.sub(REDACTED, v) if v else v


def for_analysis(synthesis):
    """What the analysis step sees of the press: the synthesis only, capped, with any outlet name the model let
    slip replaced (the prompt forbids them; code makes sure), or None."""
    if not synthesis or synthesis.get('status') != 'done':
        return None
    pat = _outlet_pattern()
    keep = lambda v: [_redact(x, pat) for x in v if isinstance(x, str)] if isinstance(v, list) else _redact(v, pat)
    return {k: keep(synthesis.get(k)) for k in ('left_summary', 'right_summary', 'agreements', 'disagreements',
                                                'nobody_mentions')}

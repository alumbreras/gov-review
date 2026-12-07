"""Legal boilerplate removed from titles before embedding, from formulas.yaml (rules per language, source, act
type…). Only the explorer uses it: the stored title never changes."""
import re
from pathlib import Path

import yaml

FILE = Path(__file__).parent / 'formulas.yaml'
FIELDS = ('lang', 'source', 'jurisdiction', 'level', 'act_type', 'stage', 'origin', 'issuer')   # what «when» can test
_loaded = {}    # path -> ((mtime, size), rules): pending() strips every title, so compile once per file version


def load(path=None):
    """[(when, compiled regex)]. A broken rule raises with its position, so a typo fails loudly, not silently."""
    try:
        conf = yaml.safe_load(Path(path or FILE).read_text()) or {}
    except yaml.YAMLError as e:
        raise ValueError(f'formulas.yaml is not valid YAML: {e}') from e
    if not isinstance(conf, dict) or not isinstance(conf.get('define') or {}, dict) \
            or not isinstance(conf.get('rules') or [], list):
        raise ValueError('formulas.yaml: needs a «define» mapping and a «rules» list')
    pieces = {k: str(v) for k, v in (conf.get('define') or {}).items()}
    return [_rule(i, r, pieces) for i, r in enumerate(conf.get('rules') or [], 1)]


def _expand(regex, pieces):
    """${name} → its «define» piece. Not string.Template: it would take a regex's own $ anchor for a placeholder."""
    return re.sub(r'\$\{(\w+)\}', lambda m: pieces[m.group(1)], regex)


def _rule(i, r, pieces):
    where = f'formulas.yaml, rule {i}'
    when = r.get('when') or {} if isinstance(r, dict) else None
    if not isinstance(when, dict) or not isinstance(r.get('regex'), str):
        raise ValueError(f'{where}: needs a regex and an optional «when» mapping')
    unknown = set(when) - set(FIELDS)
    if unknown:     # the explorer only reads FIELDS: a rule on another field would silently never apply
        raise ValueError(f'{where}: «when» can only test {", ".join(FIELDS)}, not {unknown}')
    when = {k: v if isinstance(v, list) else [v] for k, v in when.items()}
    if not all(v and all(isinstance(x, str) for x in v) for v in when.values()):
        # YAML reads an unquoted no/yes as a boolean and 1 as a number: the rule would never match
        raise ValueError(f'{where}: «when» values must be quoted strings')
    try:
        return when, re.compile(_expand(r['regex'], pieces), re.I)
    except (re.error, KeyError) as e:
        raise ValueError(f'{where}: {type(e).__name__}: {e}') from e


def rules(path=None):
    path = path or FILE     # read at call time, so tests can point FILE elsewhere
    st = Path(path).stat()
    version = (st.st_mtime_ns, st.st_size)     # size too: two edits within the clock's granularity
    cached = _loaded.get(str(path))
    if not cached or cached[0] != version:
        cached = _loaded[str(path)] = (version, load(path))
    return cached[1]


def _applies(when, act):
    return all(str(act.get(k) or '') in values for k, values in when.items())


def strip(title, act, path=None):
    """The title without the boilerplate that applies to this act; the original if nothing would be left."""
    t = title or ''
    for when, rx in rules(path):
        if _applies(when, act):
            t = rx.sub(' ', t)
    t = re.sub(r'\s+([,.;:])', r'\1', re.sub(r'\s{2,}', ' ', t)).strip(' ,.;:-')
    return t or title

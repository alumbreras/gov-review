"""Reference media for the press step, from media.yaml (public and open to corrections)."""
from pathlib import Path

import yaml

FILE = Path(__file__).parent / 'media.yaml'
LEFT = ('left', 'center_left')
RIGHT = ('center_right', 'right', 'far_right')


def load(path=FILE):
    conf = yaml.safe_load(path.read_text())
    leanings = set(conf['leanings'])
    for jur, outlets in conf['jurisdictions'].items():
        for o in outlets:
            if o.get('leaning') not in leanings or not o.get('domain') or not o.get('name'):
                raise ValueError(f'media.yaml, {jur}: invalid outlet {o}')
    return conf


def side(leaning):
    """'left', 'right' or None (center, technical, agency): the two sides the method compares."""
    return 'left' if leaning in LEFT else 'right' if leaning in RIGHT else None


def outlets(jurisdiction, conf=None, enabled_only=True):
    """Outlets for a jurisdiction and its parents (ES-CT also gets ES), most specific first."""
    conf = conf or load()
    parts = jurisdiction.split('-')
    chain = ['-'.join(parts[:i]) for i in range(len(parts), 0, -1)]
    found = [dict(o, jurisdiction=j) for j in chain for o in conf['jurisdictions'].get(j, [])]
    return [o for o in found if o.get('enabled') or not enabled_only]

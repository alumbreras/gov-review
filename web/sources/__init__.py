"""Source registry. The list of sources and their configuration live in web/sources.yaml.

To add a new format: write a module with a subclass of base.Source and register it in TYPES."""
from pathlib import Path

import yaml

from .base import Source  # noqa: F401
from .boe import Boe
from .cido import Cido
from .socrata import Socrata

TYPES = {'boe': Boe, 'socrata': Socrata, 'cido': Cido}
CONFIG = Path(__file__).resolve().parent.parent / 'sources.yaml'


def config():
    return yaml.safe_load(CONFIG.read_text())


def all_sources(enabled_only=True):
    out = {}
    for s in config()['sources']:
        if enabled_only and not s.get('enabled', True):
            continue
        if s['type'] not in TYPES:
            raise ValueError(f"Unknown source type in sources.yaml: {s['type']}")
        out[s['id']] = TYPES[s['type']](s)
    return out


def source_of(act):
    s = all_sources(enabled_only=False).get(act.get('source') or 'boe')
    if not s:
        raise ValueError(f"Source {act.get('source')} is not configured")
    return s


def text(act):
    return source_of(act).text(act)


def public():
    """Sources and jurisdictions for the web selector."""
    c = config()
    return dict(jurisdictions=c.get('jurisdictions', {}),
                sources=[{k: s.get(k) for k in ('id', 'name', 'jurisdiction', 'level', 'enabled')}
                         for s in c['sources']])

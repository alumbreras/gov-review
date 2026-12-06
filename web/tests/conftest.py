"""Test isolation. This module runs before any test module imports the app, so it decides what the app sees:
never web/.env (real API keys, real DATABASE_URL), never web/data/gov.db, never a paid provider."""
import atexit
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

# Two independent layers, so that one bug cannot open both:
# 1. GOV_REVIEW_DOTENV=0 makes llm._load_env skip web/.env.
# 2. Every sensitive variable is set to an explicit value. llm._load_env uses setdefault, so even if it did read
#    web/.env it could not override them. (Popping them instead would let the file fill them in: that happened
#    once, in a mutation test, and the suite wrote into the local PostgreSQL.)
SENSITIVE = ('DATABASE_URL', 'OPENAI_API_KEY', 'DEEPSEEK_API_KEY', 'OPENROUTER_API_KEY', 'MODEL', 'MODEL_AUDIT',
             'MONTHLY_LIMIT_USD', 'CACHE_MAX_MB', 'PRICE_INPUT_USD_MTOK', 'PRICE_OUTPUT_USD_MTOK',
             'PRICE_INPUT_USD_MTOK_AUDIT', 'PRICE_OUTPUT_USD_MTOK_AUDIT', 'PRICE_WEB_SEARCH_USD_KCALL',
             'PRESS_ENABLED', 'EMBED_MODEL', 'PRICE_EMBED_USD_MTOK', 'LOCAL_BASE_URL')
os.environ['GOV_REVIEW_DOTENV'] = '0'
os.environ.pop('GOV_REVIEW_TEST_PG', None)
for _k in SENSITIVE:
    os.environ[_k] = ''
# Anything that looks like a credential or an endpoint, even if SENSITIVE does not list it yet.
for _k in list(os.environ):
    if _k.endswith(('_KEY', '_TOKEN', '_SECRET', '_PASSWORD', '_URL')):
        os.environ[_k] = ''
os.environ['PROVIDER'] = 'mock'
os.environ['PROVIDER_AUDIT'] = 'mock'

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

import db  # noqa: E402  (must come after the environment is fixed)
import sources.base  # noqa: E402

_SESSION_DIR = Path(tempfile.mkdtemp(prefix='gov-review-tests-'))
atexit.register(shutil.rmtree, _SESSION_DIR, ignore_errors=True)
IMPORT_DB = _SESSION_DIR / 'import.db'
db.PATH = IMPORT_DB                       # app.py calls db.init() at import time
assert not db.is_pg(), 'refusing to run: the tests would reach PostgreSQL'   # checked at import, before any app
sources.base.CACHE = _SESSION_DIR / 'cache'   # never web/data/cache


@pytest.fixture(autouse=True)
def _environment_still_isolated():
    """Checked before every test: fail closed rather than let a test reach a real database or a paid model."""
    leaked = [k for k in os.environ if os.environ[k] and (k in SENSITIVE or k.endswith(
        ('_KEY', '_TOKEN', '_SECRET', '_PASSWORD', '_URL')))]
    assert not leaked, f'sensitive variables leaked into the test environment: {leaked}'
    assert os.environ.get('PROVIDER') == 'mock' and os.environ.get('PROVIDER_AUDIT') == 'mock'
    assert not db.is_pg()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch, tmp_path):
    """Every download goes through sources.base and urllib: make it fail loudly, and cache to tmp_path.
    A test that needs an act's text stubs pipeline.full_text (see test_api.py)."""
    def refuse(*a, **kw):
        raise AssertionError('a test tried to reach the network')
    monkeypatch.setattr(urllib.request, 'urlopen', refuse)
    monkeypatch.setattr(sources.base, 'CACHE', tmp_path / 'cache')


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    """An empty SQLite database for one test."""
    monkeypatch.setattr(db, 'PATH', tmp_path / 'gov.db')
    db.init()
    return db


def make_act(id_, **kw):
    a = dict(id=id_, source='boe', jurisdiction='ES', level='national', issuer='Jefatura del Estado',
             pub_date='2026-11-20', title=f'Act {id_}', act_type='Ley', priority='high',
             subjects=['tax'], extra={'k': 'v'})
    a.update(kw)
    return a

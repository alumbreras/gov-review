"""Positive controls for conftest.py: if these fail, every other test may be talking to real services."""
from pathlib import Path

import db
import llm

WEB = Path(__file__).resolve().parents[1]


def test_no_real_provider_or_key():
    assert llm.config('main')['provider'] == 'mock'
    assert llm.config('audit')['provider'] == 'mock'
    for k in ('OPENAI_API_KEY', 'DEEPSEEK_API_KEY', 'OPENROUTER_API_KEY', 'DATABASE_URL'):
        assert not llm.os.environ.get(k), k


def test_dotenv_cannot_override_the_test_values(tmp_path, monkeypatch):
    """Second layer: even with the skip flag off, a .env cannot replace what conftest set."""
    env = tmp_path / '.env'
    env.write_text('DATABASE_URL=postgresql://real/db\nOPENAI_API_KEY=sk-real\nPROVIDER=openai\n')
    monkeypatch.setattr(llm, 'ENV', env)
    monkeypatch.setenv('GOV_REVIEW_DOTENV', '1')
    llm._load_env()
    assert not db.is_pg()
    assert llm.config('main')['provider'] == 'mock'
    assert not llm.os.environ.get('OPENAI_API_KEY')


def test_dotenv_flag_really_skips_the_file(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text('GOV_REVIEW_PROBE=from-file\n')
    monkeypatch.setattr(llm, 'ENV', env)
    monkeypatch.delenv('GOV_REVIEW_PROBE', raising=False)
    llm._load_env()
    assert 'GOV_REVIEW_PROBE' not in llm.os.environ
    # positive control: the same file IS read when the flag is off
    monkeypatch.setenv('GOV_REVIEW_DOTENV', '1')
    llm._load_env()
    assert llm.os.environ.pop('GOV_REVIEW_PROBE') == 'from-file'


def test_app_import_used_a_temporary_database():
    """app.py runs db.init() at import time: that database must be the session's temporary one."""
    import app  # noqa: F401
    import conftest
    assert conftest.IMPORT_DB.exists()
    assert WEB / 'data' not in conftest.IMPORT_DB.parents
    assert db.backend() == 'sqlite'


def test_code_refuses_postgres_under_pytest_even_if_the_url_leaks(monkeypatch):
    """The guard in db.is_pg holds without conftest's help."""
    monkeypatch.setenv('DATABASE_URL', 'postgresql://real/db')
    assert not db.is_pg()
    monkeypatch.setenv('GOV_REVIEW_TEST_PG', '1')      # positive control: the explicit opt-in works
    assert db.is_pg()


def test_code_skips_dotenv_under_pytest_without_the_flag(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text('GOV_REVIEW_PROBE=from-file\n')
    monkeypatch.setattr(llm, 'ENV', env)
    monkeypatch.delenv('GOV_REVIEW_DOTENV', raising=False)
    monkeypatch.delenv('GOV_REVIEW_PROBE', raising=False)
    llm._load_env()
    assert 'GOV_REVIEW_PROBE' not in llm.os.environ


def test_network_is_refused_and_cache_is_temporary(fresh_db):
    """Positive control for _no_network: a real fetch path must hit the guard, not boe.es."""
    import pytest

    import sources.base as base
    assert WEB / 'data' not in base.CACHE.parents
    with pytest.raises(AssertionError, match='network'):
        base.cached('probe', lambda: base.get('https://www.boe.es/'))


def test_code_refuses_the_real_sqlite_file_under_pytest(monkeypatch):
    import pytest
    monkeypatch.setattr(db, 'PATH', db.DEFAULT_PATH)
    with pytest.raises(RuntimeError, match='refusing'):
        db.list_acts()

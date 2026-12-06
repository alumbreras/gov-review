"""The HTTP API end to end, with the mock provider (no LLM calls, no cost) and the act text stubbed (no network)."""
import pytest
from fastapi.testclient import TestClient

import app as app_module
import db
import pipeline
from conftest import make_act

TEXT = '\n'.join(['## Artículo 1', 'Se modifica el tipo del impuesto sobre la renta para las personas físicas '
                  'en los términos que se establecen en el presente artículo de esta ley.'] * 3)


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(pipeline, 'full_text', lambda act: TEXT)
    return TestClient(app_module.app)


def test_status_reports_mock_and_sqlite(client):
    s = client.get('/api/status').json()
    assert s['main']['provider'] == 'mock'
    assert s['database'] == 'sqlite'


def test_list_defaults_to_high_and_medium(client):
    db.save_act(make_act('h', priority='high'))
    db.save_act(make_act('m', priority='medium'))
    db.save_act(make_act('l', priority='low'))
    assert sorted(a['id'] for a in client.get('/api/acts').json()) == ['h', 'm']
    assert sorted(a['id'] for a in client.get('/api/acts', params={'priority': 'all'}).json()) == ['h', 'l', 'm']


def test_unknown_act_is_404(client):
    assert client.get('/api/acts/nope').status_code == 404
    assert client.post('/api/acts/nope/analyze', json={}).status_code == 404


def test_analyze_runs_every_step_with_the_mock(client):
    db.save_act(make_act('A1'))
    r = client.post('/api/acts/A1/analyze', json={})
    assert r.status_code == 200, r.text
    a = client.get('/api/acts/A1').json()        # TestClient runs background tasks before returning
    assert a['status'] == 'analyzed'
    assert set(a['steps']) == {'facts', 'press', 'synthesis', 'analysis', 'audit', 'verification'}
    assert all(a['steps'][s]['provider'] == 'mock' for s in ('facts', 'analysis', 'audit'))
    # press is off by default: recorded as not searched, at no cost, and the analysis runs without it
    assert a['steps']['press']['result'] == {'status': 'not_searched', 'reason': 'disabled'}
    assert a['steps']['synthesis']['result']['status'] == 'not_applicable'
    assert db.month_spend()['usd'] == 0


def test_analyze_refuses_while_running(client):
    db.save_act(make_act('A1'))
    db.set_status('A1', 'analyzing:facts')
    assert client.post('/api/acts/A1/analyze', json={}).status_code == 409


def test_analysis_without_facts_is_an_error_step(client):
    db.save_act(make_act('A1'))
    client.post('/api/acts/A1/analyze', json={'steps': ['analysis']})
    a = client.get('/api/acts/A1').json()
    assert a['status'] == 'error:analysis'
    assert 'Facts are missing' in a['steps']['analysis']['error']


def test_review_validates_status(client):
    db.save_act(make_act('A1'))
    assert client.post('/api/acts/A1/review', json={'status': 'bogus'}).status_code == 400
    r = client.post('/api/acts/A1/review', json={'status': 'returned', 'note': 'n'})
    assert r.json()['status'] == 'returned'

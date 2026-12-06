"""Analysis versions: each run is a numbered version of one act in one output language."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

import app as app_module
import db
import llm
import pipeline
from conftest import make_act

TEXT = '\n'.join(['## Artículo 1', 'Se modifica el tipo del impuesto sobre la renta para las personas físicas '
                  'en los términos que se establecen en el presente artículo de esta ley.'] * 3)


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(pipeline, 'full_text', lambda act: TEXT)
    monkeypatch.setattr(pipeline, 'OUTPUT_LANG', 'es')
    return TestClient(app_module.app)


def _run(act, lang, steps):
    """Stores one finished version with the given {step: result}."""
    run_id, version = db.start_run(act, lang)
    for name, result in steps.items():
        db.save_step(act, name, 'mock', 'mock', result, run_id=run_id)
    db.finish_run(run_id, 'done')
    return version


def test_versions_count_per_act_and_language(fresh_db):
    db.save_act(make_act('A1'))
    assert _run('A1', 'es', {'facts': {'v': 1}}) == 1
    assert _run('A1', 'es', {'facts': {'v': 2}}) == 2
    assert _run('A1', 'fr', {'facts': {'v': 'fr'}}) == 1      # another language starts its own count
    a = db.get_act('A1', 'es')
    assert a['version'] == 2 and [r['version'] for r in a['versions']] == [2, 1]
    assert a['steps']['facts']['result'] == {'v': 2}
    assert db.get_act('A1', 'es', version=1)['steps']['facts']['result'] == {'v': 1}
    assert db.get_act('A1', 'fr')['steps']['facts']['result'] == {'v': 'fr'}


def test_a_version_inherits_steps_it_did_not_rerun(fresh_db):
    db.save_act(make_act('A1'))
    _run('A1', 'es', {'facts': {'v': 1}, 'analysis': {'v': 1}})
    _run('A1', 'es', {'analysis': {'v': 2}})
    s = db.get_act('A1', 'es')['steps']
    assert s['analysis']['result'] == {'v': 2} and 'inherited_from' not in s['analysis']
    assert s['facts']['result'] == {'v': 1} and s['facts']['inherited_from'] == 1


def test_failed_steps_are_never_inherited(fresh_db):
    db.save_act(make_act('A1'))
    run_id, _ = db.start_run('A1', 'es')
    db.save_step('A1', 'facts', 'mock', 'mock', None, 'boom', run_id=run_id)
    db.finish_run(run_id, 'error', 'facts')
    _run('A1', 'es', {'analysis': {'v': 2}})
    assert 'facts' not in db.get_act('A1', 'es')['steps']
    assert db.get_act('A1', 'es', version=1)['steps']['facts']['error'] == 'boom'


def test_an_unknown_version_falls_back_to_the_latest(fresh_db):
    db.save_act(make_act('A1'))
    _run('A1', 'es', {'facts': {'v': 1}})
    assert db.get_act('A1', 'es', version=99)['version'] == 1
    assert db.get_act('A1', 'en')['steps'] == {} and db.get_act('A1', 'en')['version'] is None


def test_steps_stored_before_runs_become_version_1(fresh_db):
    db.save_act(make_act('A1'))
    db.save_step('A1', 'facts', 'openai', 'm', {'old': True}, None, 10, 5, 0.01, run_id=None)   # an older database
    db.init(legacy_lang='es')
    db.init(legacy_lang='es')                                                     # idempotent
    a = db.get_act('A1', 'es')
    assert [(r['version'], r['trigger'], r['status']) for r in a['versions']] == [(1, 'legacy', 'done')]
    assert a['steps']['facts']['result'] == {'old': True}
    assert db.month_spend()['usd'] == 0.01                                        # costs are not duplicated


def test_each_analysis_is_a_new_version_through_the_api(client):
    db.save_act(make_act('A1'))
    assert client.post('/api/acts/A1/analyze', json={}).status_code == 200
    assert client.post('/api/acts/A1/analyze', json={'steps': ['audit']}).status_code == 200
    a = client.get('/api/acts/A1').json()
    assert a['version'] == 2 and [v['status'] for v in a['versions']] == ['done', 'done']
    assert a['steps']['audit'].get('inherited_from') is None
    assert a['steps']['facts']['inherited_from'] == 1
    assert {v['lang'] for v in a['versions']} == {'es'}
    old = client.get('/api/acts/A1', params={'version': 1}).json()
    assert old['version'] == 1 and set(old['steps']) == {*pipeline.STEPS, 'verification'}


def test_a_failed_analysis_closes_its_version_as_error(client):
    db.save_act(make_act('A1'))
    client.post('/api/acts/A1/analyze', json={'steps': ['analysis']})     # facts are missing
    a = client.get('/api/acts/A1').json()
    assert a['versions'][0]['status'] == 'error' and a['versions'][0]['error'] == 'analysis'
    assert 'Facts are missing' in a['steps']['analysis']['error']


@pytest.mark.parametrize('env, expected', [
    ({}, ('en', 'English')),
    ({'OUTPUT_LANGUAGE': 'Spanish'}, ('es', 'Spanish')),
    ({'OUTPUT_LANGUAGE': 'Castellano'}, ('es', 'Castellano')),
    ({'OUTPUT_LANG': 'es'}, ('es', 'Spanish')),
    ({'OUTPUT_LANG': 'FR', 'OUTPUT_LANGUAGE': 'French'}, ('fr', 'French')),
    ({'OUTPUT_LANG': 'es', 'OUTPUT_LANGUAGE': 'English'}, ('es', 'Spanish')),     # a stale name loses
    ({'OUTPUT_LANGUAGE': 'German'}, ('de', 'German')),                            # not «ge»
    ({'OUTPUT_LANGUAGE': 'Klingon'}, ('klingon', 'Klingon')),                     # unknown: no guessed code
])
def test_output_language_setting(env, expected):
    assert pipeline.output_language(env) == expected


def test_a_restart_closes_runs_left_running(fresh_db):
    db.save_act(make_act('A1'))
    db.set_status('A1', 'analyzing:facts')
    db.start_run('A1', 'es')                       # cut off: never finished
    db.reset_interrupted()
    run = db.get_act('A1', 'es')['versions'][0]
    assert (run['status'], run['error']) == ('error', 'interrupted') and run['finished']


def test_start_run_returns_its_own_row(fresh_db):
    db.save_act(make_act('A1'))
    db.save_act(make_act('A2'))
    assert db.start_run('A1', 'es')[1] == 1
    run_id, version = db.start_run('A2', 'es')
    assert version == 1
    assert db.get_act('A2', 'es')['versions'][0]['id'] == run_id


def test_an_old_sqlite_database_gains_runs(tmp_path, monkeypatch):
    """The real upgrade path: a steps table without run_id, as created before runs existed."""
    path = tmp_path / 'old.db'
    old = sqlite3.connect(path)
    old.executescript(db.SCHEMA_SQLITE.split('create table if not exists runs')[0] + ';')
    old.execute("insert into acts(id, title) values('A1', 'x')")
    old.execute("insert into steps(act_id, step, provider, model, result) values('A1', 'facts', 'm', 'm', '{}')")
    old.commit()
    old.close()
    monkeypatch.setattr(db, 'PATH', path)
    db.init(legacy_lang='es')
    a = db.get_act('A1', 'es')
    assert a['version'] == 1 and a['steps']['facts']['result'] == {}


def test_stray_steps_never_become_a_newer_version(fresh_db):
    db.save_act(make_act('A1'))
    _run('A1', 'es', {'facts': {'v': 1}})
    _run('A1', 'es', {'facts': {'v': 2}})
    db.save_step('A1', 'facts', 'mock', 'mock', {'stray': True}, run_id=None)   # e.g. an old revision mid-rollout
    db.init(legacy_lang='es')
    a = db.get_act('A1', 'es')
    assert a['version'] == 2 and a['steps']['facts']['result'] == {'v': 2}


def test_verification_is_never_inherited(fresh_db):
    db.save_act(make_act('A1'))
    _run('A1', 'es', {'facts': {'v': 1}, 'verification': {'v': 1}})
    _run('A1', 'es', {'facts': {'v': 2}})
    assert 'verification' not in db.get_act('A1', 'es')['steps']


def test_a_new_run_builds_on_the_last_good_result(client):
    db.save_act(make_act('A1'))
    client.post('/api/acts/A1/analyze', json={'steps': ['facts']})              # v1: facts ok
    run_id, _ = db.start_run('A1', 'es')                                        # v2: facts failed
    db.save_step('A1', 'facts', 'mock', 'mock', None, 'boom', run_id=run_id)
    db.finish_run(run_id, 'error', 'facts')
    client.post('/api/acts/A1/analyze', json={'steps': ['analysis']})           # v3 continues from v1's facts
    a = client.get('/api/acts/A1').json()
    assert a['version'] == 3 and a['versions'][0]['status'] == 'done'
    assert a['steps']['analysis']['result'] and a['steps']['facts']['inherited_from'] == 1


def test_an_explicit_unknown_version_is_404(client):
    db.save_act(make_act('A1'))
    client.post('/api/acts/A1/analyze', json={})
    assert client.get('/api/acts/A1', params={'version': 1}).status_code == 200
    assert client.get('/api/acts/A1', params={'version': 7}).status_code == 404


def test_a_failed_press_search_does_not_stop_the_analysis(client, monkeypatch):
    import press
    monkeypatch.setenv('PRESS_ENABLED', '1')

    def boom(*a, **k):
        raise llm.LLMError('search timed out')
    monkeypatch.setattr(press.llm, 'search_call', boom)
    db.save_act(make_act('A1'))
    client.post('/api/acts/A1/analyze', json={})
    a = client.get('/api/acts/A1').json()
    assert a['status'] == 'analyzed' and a['versions'][0]['status'] == 'done'
    assert 'search timed out' in a['steps']['press']['error']
    assert a['steps']['synthesis']['result']['status'] == 'not_applicable'
    assert a['steps']['analysis']['result'] and a['steps']['audit']['result']


def test_a_billed_search_that_fails_still_counts_its_cost(client, monkeypatch):
    import press
    monkeypatch.setenv('PRESS_ENABLED', '1')

    def billed(*a, **k):
        raise llm.LLMError('Unreadable search answer', dict(provider='openai', model='m', tokens_in=10,
                                                            tokens_out=5, cost=0.25))
    monkeypatch.setattr(press.llm, 'search_call', billed)
    db.save_act(make_act('A1'))
    client.post('/api/acts/A1/analyze', json={})
    step = client.get('/api/acts/A1').json()['steps']['press']
    assert step['error'] and step['cost_usd'] == 0.5 and db.month_spend()['usd'] == 0.5      # two outlets, both billed

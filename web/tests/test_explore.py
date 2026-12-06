"""Act explorer: embeddings per act, the 2D map and search by meaning. Mock embeddings (hashed words), a fake
OpenAI client where the call shape matters; no network."""
import types
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

import app as app_module
import db
import explore
import llm
from conftest import make_act

TITLES = ['Ley de permisos por nacimiento y cuidado de menores', 'Permisos por duelo y cuidado de familiares',
          'Impuesto sobre la banca y entidades financieras', 'Tipos del impuesto a entidades financieras',
          'Ayudas al transporte publico y abonos', 'Abonos de transporte publico para jovenes']


@pytest.fixture(autouse=True)
def clean_state(fresh_db, monkeypatch):
    monkeypatch.setattr(explore, '_cache', {'key': None, 'data': ([], None)})
    monkeypatch.setattr(explore, '_searches', explore.deque())
    monkeypatch.setattr(explore, 'STATE', dict(explore.STATE, running=False, error=None))
    for i, t in enumerate(TITLES):
        db.save_act(make_act(f'A{i}', title=t))


def test_every_act_is_embedded_once_and_again_only_if_its_title_changes():
    assert explore.embed_missing() == (6, 0.0)
    assert explore.embed_missing() == (0, 0.0)
    db.save_act(make_act('A0', title='Otro título', subjects=[]))
    assert explore.pending(explore.model_id()) == [('A0', 'Otro título')]


def test_acts_without_title_are_skipped():
    db.save_act(make_act('B1', title='  '))
    assert 'B1' not in [a for a, _ in explore.pending('mock')]


def test_embedding_spend_counts_in_the_month(monkeypatch):
    monkeypatch.setattr(llm, 'embed', lambda texts: ([[1.0] + [0.0] * 511 for _ in texts],
                                                     dict(provider='openai', model='m', tokens_in=60, cost=0.06)))
    monkeypatch.setattr(explore, 'model_id', lambda: 'm@512')
    assert explore.embed_missing() == (6, pytest.approx(0.06))
    spend = db.month_spend()
    assert spend['usd'] == pytest.approx(0.06) and spend['tokens_in'] == 60


def test_the_map_needs_a_few_acts_and_fits_in_the_unit_square():
    explore.embed_missing(limit=3)
    assert explore.build_layout() == 0
    explore.embed_missing()
    assert explore.build_layout() == 6
    pts, total = explore.points()
    assert total == 6 and len(pts) == 6
    assert all(0 <= p['x'] <= 1 and 0 <= p['y'] <= 1 for p in pts)
    assert {'title', 'jurisdiction', 'act_type', 'priority', 'pub_date'} <= set(pts[0])


class _PgLike:
    """Exposes only what a psycopg connection has: execute and cursor, no executemany."""
    def __init__(self, c):
        self._c = c

    def execute(self, *a):
        return self._c.execute(*a)

    def cursor(self):
        return self._c.cursor()


def test_the_map_is_saved_through_a_connection_without_executemany(monkeypatch):
    explore.embed_missing()
    real = db.connect

    def pg_like(write=False):
        with real(write) as c:
            yield _PgLike(c)
    monkeypatch.setattr(db, 'connect', contextmanager(pg_like))
    assert explore.build_layout() == 6
    monkeypatch.setattr(db, 'connect', real)
    assert len(explore.points()[0]) == 6

def test_search_finds_acts_by_meaning_and_places_the_query_among_them():
    explore.embed_missing()
    explore.build_layout()
    found = explore.search('impuesto banca', k=2)
    assert {n['id'] for n in found['neighbours']} == {'A2', 'A3'}
    assert found['neighbours'][0]['similarity'] >= found['neighbours'][1]['similarity']
    pts = {p['id']: p for p in explore.points()[0]}
    xs = sorted([pts['A2']['x'], pts['A3']['x']])
    assert found['position'] and xs[0] - 0.01 <= found['position']['x'] <= xs[1] + 0.01
    assert explore.search('   ') is None


def test_search_is_rate_limited(monkeypatch):
    explore.embed_missing()
    explore.build_layout()
    monkeypatch.setattr(explore, 'SEARCHES_PER_MINUTE', 2)
    explore.search('banca')
    explore.search('banca')
    with pytest.raises(OverflowError):
        explore.search('banca')


def test_embeddings_call_shape_and_cost(monkeypatch):
    seen = {}

    class Fake:
        def __init__(self, api_key):
            self.embeddings = self

        def create(self, **kw):
            seen.update(kw)
            data = [types.SimpleNamespace(index=1, embedding=[2.0]), types.SimpleNamespace(index=0, embedding=[1.0])]
            return types.SimpleNamespace(data=data, usage=types.SimpleNamespace(total_tokens=1_000_000))
    import openai
    monkeypatch.setattr(openai, 'OpenAI', Fake)
    monkeypatch.setattr(llm, 'config', lambda role='main': dict(provider='deepseek'))
    monkeypatch.setenv('OPENAI_API_KEY', 'k')
    monkeypatch.setenv('PRICE_EMBED_USD_MTOK', '0.02')
    vectors, usage = llm.embed(['a', 'b'])
    assert vectors == [[1.0], [2.0]] and usage['cost'] == pytest.approx(0.02)
    assert seen['dimensions'] == llm.EMBED_DIM and seen['input'] == ['a', 'b']
    monkeypatch.delenv('PRICE_EMBED_USD_MTOK')
    assert llm.embed(['a'])[1]['cost'] == pytest.approx(llm.EMBED_DEFAULT_PRICE)     # built-in default price
    monkeypatch.setenv('EMBED_MODEL', 'another-model')
    assert llm.embed(['a'])[1]['cost'] is None


def test_a_build_needs_a_price_under_a_monthly_limit(monkeypatch):
    monkeypatch.setattr(llm, 'config', lambda role='main': dict(provider='openai'))
    monkeypatch.setenv('OPENAI_API_KEY', 'k')
    monkeypatch.setenv('MONTHLY_LIMIT_USD', '5')
    monkeypatch.setenv('EMBED_MODEL', 'another-model')
    monkeypatch.setattr(explore.threading, 'Thread', lambda **k: pytest.fail('must not start'))
    assert 'PRICE_EMBED_USD_MTOK' in explore.start_build()
    monkeypatch.setenv('PRICE_EMBED_USD_MTOK', '1000000')
    assert explore.start_build() == 'over the monthly limit'


def test_api_builds_the_map_and_searches(monkeypatch):
    monkeypatch.setattr(explore.threading, 'Thread', lambda target, daemon: types.SimpleNamespace(start=target))
    c = TestClient(app_module.app)
    assert c.get('/api/explore').json()['points'] == []
    assert c.post('/api/explore/build').status_code == 200
    d = c.get('/api/explore').json()
    assert len(d['points']) == 6 and d['total_acts'] == 6 and d['build']['running'] is False
    r = c.get('/api/explore/search', params={'q': 'transporte abonos', 'k': 2})
    assert {n['id'] for n in r.json()['neighbours']} == {'A4', 'A5'}
    assert c.get('/api/explore/search', params={'q': ' '}).status_code == 400
    monkeypatch.setattr(explore, 'SEARCHES_PER_MINUTE', 0)
    assert c.get('/api/explore/search', params={'q': 'x'}).status_code == 429


def test_official_subjects_join_the_title_and_trigger_a_new_embedding():
    explore.embed_missing()
    db.save_act(make_act('A0', title=TITLES[0], subjects=['Familia', 'Jornada laboral']))
    assert explore.pending(explore.model_id()) == [('A0', f'{TITLES[0]}. Familia, Jornada laboral')]
    assert explore.text_of({'title': 'T', 'subjects': '[]'}) == 'T' and explore.text_of({'title': ''}) == ''


def test_the_query_sits_by_its_closest_act_not_between_distant_groups(monkeypatch):
    monkeypatch.setattr(explore.db, '_all', lambda c, q, args=(): [
        {'act_id': 'near', 'x': 0.1, 'y': 0.1}, {'act_id': 'mate', 'x': 0.12, 'y': 0.1},
        {'act_id': 'far', 'x': 0.9, 'y': 0.9}])
    pos = explore._place(['near', 'far', 'mate'], [0.6, 0.59, 0.5])
    assert 0.1 <= pos['x'] <= 0.12 and pos['y'] == pytest.approx(0.1)


def _paid(monkeypatch, cost=0.01):
    """Mock vectors billed like OpenAI, under a non-mock model name (mock spend is not counted)."""
    monkeypatch.setattr(explore, 'model_id', lambda: 'm@512')
    monkeypatch.setattr(llm, 'embed', lambda texts: ([llm._mock_vector(t) for t in texts],
                                                     dict(provider='openai', model='m', tokens_in=7, cost=cost)))


def test_a_second_build_cannot_start_while_one_runs(monkeypatch):
    started = []
    monkeypatch.setattr(explore.threading, 'Thread', lambda target, daemon: types.SimpleNamespace(
        start=lambda: started.append(1)))
    assert explore.start_build() is None and explore.start_build() == 'already running' and started == [1]


def test_re_embedding_keeps_the_spend_already_made(monkeypatch):
    _paid(monkeypatch)
    explore.embed_missing()
    db.save_act(make_act('A0', title='Otro título'))
    explore.embed_missing()
    assert db.month_spend()['usd'] == pytest.approx(0.02)     # two batches of 0.01; without adding up: 0.0183


def test_searches_count_in_the_monthly_spend_and_respect_the_limit(monkeypatch):
    _paid(monkeypatch, cost=0.0)
    explore.embed_missing()
    explore.build_layout()
    _paid(monkeypatch, cost=0.5)
    explore.search('banca')
    explore.search('transporte')
    assert db.month_spend()['usd'] == pytest.approx(1.0)
    monkeypatch.setattr(llm, 'embed_config', lambda: dict(provider='openai', ready=True, price=0.02))
    monkeypatch.setenv('MONTHLY_LIMIT_USD', '1')
    with pytest.raises(PermissionError):
        explore.search('banca')
    assert explore._vectors(explore.model_id())[0] == [f'A{i}' for i in range(6)]    # no vector row for searches


def test_search_sees_a_new_map_with_the_same_number_of_acts():
    explore.embed_missing()
    explore.build_layout()
    explore.search('banca')
    old = explore._cache['key']
    with db.connect(write=True) as c:
        c.execute(db._sql('update layout set x = x / 2'))
    explore._matrix(explore.model_id())
    assert explore._cache['key'] != old


def test_the_map_shows_only_the_current_model(monkeypatch):
    explore.embed_missing()
    explore.build_layout()
    monkeypatch.setattr(explore, 'model_id', lambda: 'other@512')
    assert explore.points()[0] == []


def test_an_api_failure_is_an_llm_error(monkeypatch):
    class Down:
        def __init__(self, api_key):
            self.embeddings = self

        def create(self, **kw):
            raise ConnectionError('network down')
    import openai
    monkeypatch.setattr(openai, 'OpenAI', Down)
    monkeypatch.setattr(llm, 'config', lambda role='main': dict(provider='openai'))
    monkeypatch.setenv('OPENAI_API_KEY', 'k')
    with pytest.raises(llm.LLMError, match='network down'):
        llm.embed(['a'])


def test_a_build_reports_its_total_and_phase_to_any_page(monkeypatch):
    """The progress lives on the server: a page opened mid-build reads «N of M», then «drawing the map»."""
    seen = []
    real_layout = explore.build_layout
    monkeypatch.setattr(explore, 'build_layout', lambda: seen.append(dict(explore.STATE)) or real_layout())
    monkeypatch.setattr(explore.threading, 'Thread', lambda target, daemon: types.SimpleNamespace(start=target))
    assert explore.start_build() is None
    assert seen[0]['total'] == 6 and seen[0]['embedded'] == 6 and seen[0]['phase'] == 'layout'
    assert explore.STATE['running'] is False and explore.STATE['phase'] is None and explore.STATE['error'] is None

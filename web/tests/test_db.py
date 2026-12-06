import db
from conftest import make_act


def test_save_and_get_roundtrip_keeps_json_fields(fresh_db):
    db.save_act(make_act('A1', subjects=['tax', 'housing'], extra={'stage': 'final'}))
    a = db.get_act('A1')
    assert a['subjects'] == ['tax', 'housing']
    assert a['extra'] == {'stage': 'final'}
    assert a['steps'] == {}
    assert a['review'] == {'status': 'pending', 'note': ''}
    assert db.get_act('missing') is None


def test_save_act_upserts(fresh_db):
    db.save_act(make_act('A1', title='old'))
    db.save_act(make_act('A1', title='new'))
    assert db.get_act('A1')['title'] == 'new'
    assert len(db.list_acts()) == 1


def test_list_order_is_date_then_priority(fresh_db):
    db.save_act(make_act('old-high', pub_date='2026-11-01', priority='high'))
    db.save_act(make_act('new-low', pub_date='2026-11-30', priority='low'))
    db.save_act(make_act('new-high', pub_date='2026-11-30', priority='high'))
    assert [a['id'] for a in db.list_acts()] == ['new-high', 'new-low', 'old-high']


def test_list_filters(fresh_db):
    db.save_act(make_act('es', jurisdiction='ES', priority='high'))
    db.save_act(make_act('ct', jurisdiction='ES-CT', level='regional', priority='low', title='Llei catalana'))
    db.save_act(make_act('mad', jurisdiction='ES-MD', priority='medium'))
    db.save_act(make_act('esx', jurisdiction='ESX', priority='low'))     # shares the prefix, is not a child
    ids = lambda **kw: sorted(a['id'] for a in db.list_acts(**kw))
    assert ids(priorities=['high', 'medium']) == ['es', 'mad']
    assert ids(jurisdiction='ES') == ['ct', 'es', 'mad']        # a jurisdiction includes its children...
    assert ids(jurisdiction='ES-CT') == ['ct']                   # ...but not its parent or a lookalike
    assert ids(level='regional') == ['ct']
    assert ids(search='catalana') == ['ct']
    assert ids(search='CATALANA') == ['ct']


def test_list_reports_cost_and_review(fresh_db):
    db.save_act(make_act('paid'))
    db.save_act(make_act('free'))
    db.save_step('paid', 'facts', 'openai', 'm', {'x': 1}, None, 10, 5, 0.0125, run_id=None)
    db.save_step('paid', 'analysis', 'openai', 'm', {'x': 2}, None, 10, 5, 0.0100, run_id=None)
    db.save_step('free', 'facts', 'mock', 'mock', {'x': 1}, None, 1, 1, None, run_id=None)
    db.save_review('paid', 'approved', '')
    rows = {a['id']: a for a in db.list_acts()}
    assert rows['paid']['cost_usd'] == 0.0225
    assert rows['paid']['review'] == 'approved'
    assert rows['free']['cost_usd'] is None
    assert rows['free']['review'] == 'pending'


def test_latest_run_of_each_step_wins(fresh_db):
    db.save_act(make_act('A1'))
    db.save_step('A1', 'facts', 'mock', 'mock', {'run': 1}, run_id=None)
    db.save_step('A1', 'facts', 'mock', 'mock', {'run': 2}, run_id=None)
    assert db.get_act('A1')['steps']['facts']['result'] == {'run': 2}


def test_month_spend_ignores_mock_and_code(fresh_db):
    db.save_step('A1', 'facts', 'openai', 'm', None, None, 100, 50, 0.5, run_id=None)
    db.save_step('A1', 'facts', 'mock', 'mock', None, None, 100, 50, 9.0, run_id=None)
    db.save_step('A1', 'verification', 'code', '-', None, None, 0, 0, 9.0, run_id=None)
    assert db.month_spend() == {'usd': 0.5, 'tokens_in': 100, 'tokens_out': 50}


def test_reset_interrupted_only_touches_running_acts(fresh_db):
    for id_, status in (('a', 'analyzing'), ('b', 'analyzing:facts'), ('c', 'analyzed'), ('d', 'error:audit')):
        db.save_act(make_act(id_))
        db.set_status(id_, status)
    db.reset_interrupted()
    got = {a['id']: a['status'] for a in db.list_acts()}
    assert got == {'a': 'error:interrupted', 'b': 'error:interrupted', 'c': 'analyzed', 'd': 'error:audit'}


def test_issuers_counts_local_acts(fresh_db):
    db.save_act(make_act('l1', level='local', issuer='Ajuntament de Badalona', jurisdiction='ES-CT'))
    db.save_act(make_act('l2', level='local', issuer='Ajuntament de Badalona', jurisdiction='ES-CT'))
    db.save_act(make_act('n1'))
    assert db.issuers() == [{'issuer': 'Ajuntament de Badalona', 'jurisdiction': 'ES-CT', 'n': 2}]


def test_search_treats_wildcards_literally(fresh_db):
    db.save_act(make_act('under', title='Ley_1 de prueba'))
    db.save_act(make_act('other', title='Leyx1 sin guion bajo'))
    db.save_act(make_act('pct', title='Rebaja del 10% del IVA'))
    ids = lambda q: sorted(a['id'] for a in db.list_acts(search=q))
    assert ids('Ley_1') == ['under']           # '_' is not "any character"
    assert ids('%') == ['pct']                 # '%' is not "anything"
    assert ids('ley') == ['other', 'under']

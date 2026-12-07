"""Decree-laws and the Congress decisions on them (issue #32): linked by number, shown through the API, and the
resolutions hidden from the feed by the BOE priority rules."""
from fastapi.testclient import TestClient

import app as app_module
import db
import sources
from conftest import make_act
from sources.base import priority

RDL = 'Real Decreto-ley {n}/2026, de 20 de noviembre, de medidas urgentes {n}'
RULING = ('Resolución de 26 de noviembre de 2026, del Congreso de los Diputados, por la que se ordena la publicación '
          'del Acuerdo de {kind} del Real Decreto-ley {n}/2026, de 20 de noviembre, de medidas urgentes.')


def _decree(n, **kw):
    db.save_act(make_act(f'RDL{n}', title=RDL.format(n=n), act_type='Real Decreto-ley', **kw))


def _ruling(id_, n, kind='convalidación', **kw):
    db.save_act(make_act(id_, title=RULING.format(n=n, kind=kind), act_type='Resolución', priority='hidden',
                         pub_date='2026-11-27', url_html=f'https://www.boe.es/x/{id_}', **kw))


def _client():
    return TestClient(app_module.app)


def test_a_validated_decree_law_links_its_resolution(fresh_db):
    _decree(3)
    _decree(33)                     # lookalike number: «3/2026» must not take the ruling on «33/2026»
    _ruling('R33', 33)
    d = _client().get('/api/acts/RDL33').json()['decree_law']
    assert d['state'] == 'validated'
    assert [(e['kind'], e['id'], e['url']) for e in d['events']] == [('validated', 'R33', 'https://www.boe.es/x/R33')]
    assert _client().get('/api/acts/RDL3').json()['decree_law'] == {'state': 'pending', 'events': []}


def test_a_repeal_wins_over_a_validation(fresh_db):
    _decree(5)
    _ruling('R5a', 5)
    _ruling('R5b', 5, kind='derogación')
    assert _client().get('/api/acts/RDL5').json()['decree_law']['state'] == 'repealed'


def test_other_wordings_are_linked_but_a_decision_never_borrows_another_sentences_decree(fresh_db):
    _decree(11)
    _decree(12)
    db.save_act(make_act('R11', act_type='Resolución', title=(
        'Resolución de 26 de noviembre de 2026, del Congreso de los Diputados, por la que se ordena la publicación '
        'del Acuerdo de convalidación y tramitación como proyecto de ley del Real Decreto-Ley 11/2026, de 20 de '
        'noviembre.')))
    db.save_act(make_act('R99', act_type='Resolución', title=(
        'Acuerdo de convalidación de un convenio. Se publica en aplicación del Real Decreto-ley 12/2026, de 20 '
        'de noviembre.')))
    assert _client().get('/api/acts/RDL11').json()['decree_law']['state'] == 'validated'
    assert _client().get('/api/acts/RDL12').json()['decree_law']['state'] == 'pending'


def test_the_resolution_points_back_to_its_decree(fresh_db):
    _decree(7)
    _ruling('R7', 7)
    _ruling('R8', 8)                # its decree-law was never read
    assert _client().get('/api/acts/R7').json()['decree_law'] == {'decision': 'validated', 'of': 'RDL7'}
    assert _client().get('/api/acts/R8').json()['decree_law'] == {'decision': 'validated', 'of': None}


def test_the_list_carries_the_state_and_other_acts_carry_nothing(fresh_db):
    _decree(9, priority='high')
    _ruling('R9', 9)
    db.save_act(make_act('L1', title='Ley 1/2026, de presupuestos', act_type='Ley'))
    # a decree-law from another source with the same number is not the BOE one
    db.save_act(make_act('DOGC1', source='dogc', title=RDL.format(n=9), act_type='Real Decreto-ley'))
    acts = {a['id']: a for a in _client().get('/api/acts?priority=all').json()}
    assert acts['RDL9']['decree_law']['state'] == 'validated'
    assert 'decree_law' not in acts['L1'] and 'decree_law' not in acts['DOGC1']


def test_the_boe_rules_hide_the_rulings_but_not_other_resolutions():
    boe = next(s for s in sources.config()['sources'] if s['id'] == 'boe')
    ruling = dict(origin='Estatal', act_type='Resolución', title=RULING.format(n=3, kind='convalidación'))
    other = dict(origin='Estatal', act_type='Resolución', title='Resolución de 1 de diciembre, de la Secretaría…')
    assert priority(ruling, boe['priority'], boe['default_priority']) == 'hidden'
    assert priority(other, boe['priority'], boe['default_priority']) == 'low'

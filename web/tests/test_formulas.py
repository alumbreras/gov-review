"""Legal boilerplate stripped from titles before embedding (formulas.yaml): rules per language/source, loud errors
on a broken rule, and the explorer actually embedding the stripped text."""
import formulas
import pytest

import db
import explore
from conftest import make_act

BOE = ('Real Decreto 1002/2026, de 18 de noviembre, por el que se regula la concesión directa de subvenciones '
       'para la cooperación al desarrollo')
CIDO = "Aprovació inicial de l'expedient núm. 12/2026 de modificació de l'ordenança fiscal de la taxa d'escombraries"


def test_the_spanish_formula_goes_and_the_topic_stays():
    stripped = formulas.strip(BOE, {'lang': 'es'})
    assert stripped == 'la concesión directa de subvenciones para la cooperación al desarrollo'


def test_the_catalan_formula_goes_and_the_topic_stays():
    assert formulas.strip(CIDO, {'lang': 'ca'}) == "modificació de l'ordenança fiscal de la taxa d'escombraries"


def test_a_rule_applies_only_to_the_acts_its_when_names(tmp_path):
    f = tmp_path / 'f.yaml'
    f.write_text("rules:\n  - {when: {lang: [ca], source: [cido]}, regex: '^edicte\\s*'}\n")
    assert formulas.strip('Edicte sobre la piscina', {'lang': 'ca', 'source': 'cido'}, f) == 'sobre la piscina'
    # lookalikes: right language but another source, and the right source in another language
    assert formulas.strip('Edicte sobre la piscina', {'lang': 'ca', 'source': 'dogc'}, f) == 'Edicte sobre la piscina'
    assert formulas.strip('Edicte sobre la piscina', {'lang': 'es', 'source': 'cido'}, f) == 'Edicte sobre la piscina'


@pytest.mark.parametrize('title, lang, expected', [
    ('Ley de Industria', 'es', 'Ley de Industria'),                     # a kind of act with no number: its words stay
    ('Plan de 2030 para el clima', 'es', 'Plan de 2030 para el clima'),  # plain numbers are topic
    ('Ordenança de 25 pisos turístics', 'ca', 'Ordenança de 25 pisos turístics'),
    ('Orden HAC/12/2026, por la que se regula el impuesto sobre los 5 gatos', 'es', 'el impuesto sobre los 5 gatos'),
    ('Acuerdo de la junta, por el que se aprueba X', 'es', 'Acuerdo de la junta, X'),   # lowercase: not an issuer
    ('Resolución de 3 de noviembre de 2026, de la Secretaría de Estado, por la que se convocan ayudas', 'es',
     'ayudas'),
    ("Decret 120/2026, de 4 d’octubre, pel qual s'aprova el pressupost", 'ca', 'el pressupost'),   # typographic ’
])
def test_formulas_go_and_lookalike_topic_words_stay(title, lang, expected):
    assert formulas.strip(title, {'lang': lang}) == expected


def test_a_title_that_is_all_formula_is_kept_whole():
    assert formulas.strip('Anuncio', {'lang': 'es'}) == 'Anuncio'


def test_shared_pieces_are_substituted(tmp_path):
    f = tmp_path / 'f.yaml'
    f.write_text("define: {m: '(?:enero|mayo)'}\nrules:\n  - {regex: ' de ${m}'}\n")
    assert formulas.strip('Plan de mayo de pesca', {}, f) == 'Plan de pesca'


@pytest.mark.parametrize('rule, error', [
    ("{regex: '(unclosed'}", 'rule 2: error'),
    ("{regex: '${nowhere}'}", 'rule 2: KeyError'),
    ("{when: {colour: [red]}, regex: 'x'}", 'rule 2: «when» can only test'),
    ("{when: [lang], regex: 'x'}", 'rule 2: needs a regex'),
    ("{when: {lang: [es]}}", 'rule 2: needs a regex'),
    ("'just a string'", 'rule 2: needs a regex'),
    ("{when: {lang: [no]}, regex: 'x'}", 'rule 2: «when» values must be quoted'),   # YAML: no → False
    ("{when: {lang: []}, regex: 'x'}", 'rule 2: «when» values must be quoted'),
])
def test_a_broken_rule_fails_loudly_with_its_position(tmp_path, rule, error):
    f = tmp_path / 'f.yaml'
    f.write_text(f"rules:\n  - {{regex: 'ok'}}\n  - {rule}\n")
    with pytest.raises(ValueError, match=error):
        formulas.load(f)


@pytest.mark.parametrize('text', ["rules: [{regex: 'x'\n", 'rules: {regex: x}', '- a list'])
def test_a_broken_file_fails_loudly(tmp_path, text):
    f = tmp_path / 'f.yaml'
    f.write_text(text)
    with pytest.raises(ValueError, match='formulas.yaml'):
        formulas.load(f)


def test_a_regex_may_end_with_a_dollar_anchor(tmp_path):
    f = tmp_path / 'f.yaml'
    f.write_text("rules:\n  - {regex: ' final$'}\n")
    assert formulas.strip('Pla final', {}, f) == 'Pla'


def test_the_shipped_rules_load():
    assert len(formulas.load()) > 5


def test_the_explorer_embeds_the_stripped_title(fresh_db):
    db.save_act(make_act('B1', title=BOE, lang='es', subjects=[]))
    db.save_act(make_act('C1', title=CIDO, lang='ca', source='cido', subjects=['Hisenda']))
    texts = dict(explore.pending('mock'))
    assert texts['B1'] == 'la concesión directa de subvenciones para la cooperación al desarrollo'
    assert texts['C1'] == "modificació de l'ordenança fiscal de la taxa d'escombraries. Hisenda"


def test_editing_the_rules_re_embeds_only_the_acts_whose_text_changes(fresh_db, tmp_path, monkeypatch):
    db.save_act(make_act('B1', title=BOE, lang='es', subjects=[]))
    db.save_act(make_act('C1', title=CIDO, lang='ca', source='cido', subjects=[]))
    explore.embed_missing()
    f = tmp_path / 'f.yaml'
    # the shipped rules plus one more that only Catalan titles match
    f.write_text(formulas.FILE.read_text() + "  - {when: {lang: [ca]}, regex: 'escombraries'}\n")
    monkeypatch.setattr(formulas, 'FILE', f)
    assert [a for a, _ in explore.pending('mock')] == ['C1']

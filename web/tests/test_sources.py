import os

import sources.base as base

AKN = b'''<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act>
<preface><p><docTitle>LLEI 1/2026</docTitle></p></preface>
<body><article><num>Article 1</num><heading>Objecte</heading><content><p>Aquesta  llei
regula   el que regula.</p></content></article></body></act></akomaNtoso>'''

AKN_ESCAPED_HTML = b'''<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><body>
<content value="&lt;p&gt;Primer paragraf&lt;/p&gt;&lt;p&gt;Segon&lt;/p&gt;"/></body></act></akomaNtoso>'''


def test_akoma_ntoso_headings_and_paragraphs():
    """⚠️ CHARACTERIZATION: a <docTitle> inside a <p> comes out twice (paragraph, then heading). Harmless for
    the LLM, pinned so a refactor of the parser does not change it by accident."""
    assert base.akoma_ntoso_text(AKN).splitlines() == [
        'LLEI 1/2026', '## LLEI 1/2026', '## Article 1', '## Objecte', 'Aquesta llei regula el que regula.']


def test_akoma_ntoso_dogc_variant_with_html_in_an_attribute():
    assert base.akoma_ntoso_text(AKN_ESCAPED_HTML) == 'Primer paragraf\nSegon'


def test_downloaded_text_detects_the_format():
    assert base.downloaded_text(b'') == ''
    assert 'Objecte' in base.downloaded_text(AKN)
    assert base.downloaded_text(b'<html><p>Hola</p><p>m&oacute;n</p></html>') == 'Hola\nmón'


def test_trim_cache_deletes_oldest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(base, 'CACHE', tmp_path)
    monkeypatch.setenv('CACHE_MAX_MB', '0.0025')         # 2,500 bytes
    for i, name in enumerate(('old', 'mid', 'new')):
        f = tmp_path / name
        f.write_bytes(b'x' * 1000)
        os.utime(f, (1_000_000 + i, 1_000_000 + i))
    base._trim_cache()
    assert sorted(p.name for p in tmp_path.iterdir()) == ['mid', 'new']


def test_trim_cache_without_limit_keeps_everything(tmp_path, monkeypatch):
    monkeypatch.setattr(base, 'CACHE', tmp_path)
    monkeypatch.delenv('CACHE_MAX_MB', raising=False)
    (tmp_path / 'a').write_bytes(b'x' * 10_000)
    base._trim_cache()
    assert (tmp_path / 'a').exists()

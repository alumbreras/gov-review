"""The public media list: valid entries and both sides present wherever the press step runs."""
import pytest

import media


def test_media_yaml_is_valid():
    conf = media.load()
    names = [o['name'] for outlets in conf['jurisdictions'].values() for o in outlets]
    assert len(names) == len(set(names))


@pytest.mark.parametrize('jurisdiction', ['ES', 'ES-CT'])
def test_every_monitored_jurisdiction_has_both_sides_enabled(jurisdiction):
    sides = {media.side(o['leaning']) for o in media.outlets(jurisdiction)}
    assert {'left', 'right'} <= sides


def test_a_region_inherits_its_country_outlets():
    es = {o['name'] for o in media.outlets('ES', enabled_only=False)}
    ct = {o['name'] for o in media.outlets('ES-CT', enabled_only=False)}
    assert es < ct and 'Ara' in ct and 'Ara' not in es


def test_sides():
    assert [media.side(x) for x in ('left', 'center_left', 'center', 'center_right', 'far_right', 'agency')] == \
        ['left', 'left', None, 'right', 'right', None]


def test_an_invalid_leaning_is_rejected(tmp_path):
    f = tmp_path / 'm.yaml'
    f.write_text('leanings: [left]\njurisdictions:\n  ES:\n    - {name: X, domain: x.es, leaning: wrong}\n')
    with pytest.raises(ValueError):
        media.load(f)

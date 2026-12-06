"""Step 3: press coverage restricted to media.yaml outlets, and its synthesis. No LLM or network: mock provider,
and a fake OpenAI client where the real call shape matters."""
import types

import pytest

import llm
import pipeline
import press
from conftest import make_act


@pytest.fixture(autouse=True)
def press_on(monkeypatch):
    monkeypatch.setenv('PRESS_ENABLED', '1')

OUTLETS = [{'name': 'Left Daily', 'domain': 'left.es', 'leaning': 'left'},
           {'name': 'Right Post', 'domain': 'right.es', 'leaning': 'center_right'}]


def piece(url, **kw):
    return {'url': url, 'title': 't', 'about_this_act': True, 'main_argument': 'a', 'stance': 'neutral',
            'read_at_source': True, **kw}


def test_only_pieces_on_enabled_outlets_survive():
    raw = {'pieces': [piece('https://www.left.es/a'), piece('https://left.es/a2'),
                      piece('https://left.es.evil.com/x'),          # lookalike host
                      piece('https://notleft.es/x'),                # suffix without the dot
                      piece('https://madrid.left.es/x'),            # regional edition: not the main site
                      piece('https://other.com/x'),                 # off the list
                      piece('https://right.es/b', about_this_act=False),
                      piece('https://www.left.es/a'),               # duplicate
                      piece('https://right.es/c', read_at_source='yes')]}
    got = press.clean_pieces(raw, OUTLETS)
    assert [p['url'] for p in got] == ['https://www.left.es/a', 'https://right.es/c', 'https://left.es/a2']
    assert [p['side'] for p in got] == ['left', 'right', 'left']
    assert got[1]['read_at_source'] is False and got[1]['outlet'] == 'Right Post'


def test_press_is_not_searched_below_high_priority():
    result, usage = press.step_press(make_act('A1', priority='medium'), {}, 'p', 'Spanish')
    assert result['status'] == 'not_searched' and usage['provider'] == 'code' and usage['cost'] == 0


def test_press_with_the_mock_finds_both_sides():
    result, usage = press.step_press(make_act('A1'), {'plain_summary': 's'}, 'p', 'Spanish')
    assert result['status'] == 'searched' and result['by_side'] == {'left': 1, 'right': 1}
    assert {p['outlet'] for p in result['pieces']} == {'elDiario.es', 'El Mundo'}


@pytest.mark.parametrize('press_result, status', [
    (None, 'not_applicable'),
    ({'status': 'no_coverage', 'pieces': []}, 'not_applicable'),
    ({'status': 'searched', 'by_side': {'left': 2, 'right': 0}, 'pieces': []}, 'one_side'),
])
def test_synthesis_needs_both_sides(press_result, status, monkeypatch):
    monkeypatch.setattr(llm, 'call', lambda *a, **k: pytest.fail('no LLM call expected'))
    result, usage = press.step_synthesis(press_result, 'p')
    assert result['status'] == status and usage['provider'] == 'code'


def test_the_analysis_sees_the_synthesis_but_no_outlet_or_party(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, 'call', lambda system, user_input, **k: (seen.update(input=user_input), ({}, {}))[1])
    synthesis = {'status': 'done', 'left_summary': 'L', 'right_summary': 'R', 'agreements': ['both agree'],
                 'disagreements': [], 'nobody_mentions': [], 'outlets': ['Left Daily']}
    pipeline.step_analysis(make_act('A1'), 'text', {'sponsor': {'text': 'Ministry'}}, synthesis)
    assert 'both agree' in seen['input']
    assert 'Left Daily' not in seen['input'] and 'Ministry' not in seen['input']
    pipeline.step_analysis(make_act('A1'), 'text', {}, {'status': 'one_side'})
    assert 'None available for this act' in seen['input']


class FakeOpenAI:
    """Records the request and answers like the Responses API with two web searches."""
    last = None

    def __init__(self, api_key):
        self.responses = self

    def create(self, **kw):
        FakeOpenAI.last = kw
        ns = types.SimpleNamespace
        search = ns(type='web_search_call', action=ns(sources=[ns(url='https://left.es/found')]))
        cite = ns(type='url_citation', url='https://right.es/cited')
        out = [search, ns(type='web_search_call', action=None), ns(type='message', content=[ns(annotations=[cite])])]
        return types.SimpleNamespace(output=out, output_text='Here: ```json\n{"pieces": []}\n```',
                                     usage=types.SimpleNamespace(input_tokens=1_000_000, output_tokens=0))


@pytest.fixture
def openai_cfg(monkeypatch):
    import openai
    monkeypatch.setattr(openai, 'OpenAI', FakeOpenAI)
    cfg = dict(provider='openai', model='m', key='k', ready=True, price_input=1.0, price_output=2.0)
    monkeypatch.setattr(llm, 'config', lambda role='main': cfg)
    return cfg


def test_search_is_restricted_to_the_domains_and_billed_per_call(openai_cfg, monkeypatch):
    monkeypatch.setenv('PRICE_WEB_SEARCH_USD_KCALL', '10')
    obj, usage = llm.search_call('sys', 'in', ['left.es', 'right.es'])
    assert obj == {'pieces': []}
    assert FakeOpenAI.last['tools'] == [{'type': 'web_search', 'filters': {'allowed_domains': ['left.es', 'right.es']}}]
    assert usage['searches'] == 2 and usage['cost'] == pytest.approx(1.0 + 2 * 10 / 1000)
    assert usage['sources'] == ['https://left.es/found', 'https://right.es/cited']
    assert FakeOpenAI.last['include'] == ['web_search_call.action.sources'] and 'max_tool_calls' not in FakeOpenAI.last
    llm.search_call('sys', 'in', ['left.es'], max_searches=4)
    assert FakeOpenAI.last['max_tool_calls'] == 4


def test_search_cost_is_unknown_without_a_search_price(openai_cfg):
    assert llm.search_call('sys', 'in', ['left.es'])[1]['cost'] is None


def test_search_needs_openai(monkeypatch):
    monkeypatch.setattr(llm, 'config', lambda role='main': dict(provider='deepseek', model='m', key='k', ready=True))
    with pytest.raises(llm.LLMError, match='PROVIDER=openai'):
        llm.search_call('sys', 'in', ['left.es'])


def test_other_providers_skip_press_at_no_cost(monkeypatch):
    monkeypatch.setattr(llm, 'config', lambda role='main': dict(provider='deepseek', model='m', ready=True))
    result, usage = press.step_press(make_act('A1'), {}, 'p', 'Spanish')
    assert result == {'status': 'not_searched', 'reason': 'provider'} and usage['cost'] == 0


def test_long_web_text_is_cut():
    got = press.clean_pieces({'pieces': [piece('https://left.es/a', main_argument='x' * 5000)]}, OUTLETS)
    assert len(got[0]['main_argument']) == press.MAX_CHARS
    cut = press.for_analysis({'status': 'done', 'left_summary': 'y' * 5000, 'agreements': ['z' * 5000, 3]})
    assert len(cut['left_summary']) == press.MAX_CHARS and cut['agreements'] == ['z' * press.MAX_CHARS]


@pytest.mark.parametrize('url', ['javascript://left.es/%0aalert(1)', 'https://evil.com\\@left.es/a',
                                 'https://user@left.es/a', 'https://left.es:8080/a', 'ftp://left.es/a', 5, None])
def test_unsafe_or_odd_urls_are_dropped(url):
    assert press.clean_pieces({'pieces': [piece(url)]}, OUTLETS) == []


def test_malformed_answers_do_not_crash():
    for raw in ({'pieces': ['x', None, 3]}, {'pieces': 'x'}, ['x'], None):
        assert press.clean_pieces(raw, OUTLETS) == []


def test_only_pieces_marked_about_this_act_are_kept():
    raw = {'pieces': [piece('https://left.es/a', about_this_act=None),
                      piece('https://left.es/b', about_this_act='false'), piece('https://left.es/c')]}
    assert [p['url'] for p in press.clean_pieces(raw, OUTLETS)] == ['https://left.es/c']


def test_only_urls_the_search_returned_are_kept():
    raw = {'pieces': [piece('https://www.left.es/real/'), piece('https://left.es/invented'),
                      piece('https://right.es/b?utm_source=x')]}
    got = press.clean_pieces(raw, OUTLETS, sources=['https://left.es/real', 'https://www.right.es/b/'])
    assert [p['url'] for p in got] == ['https://www.left.es/real/', 'https://right.es/b?utm_source=x']


def test_the_cap_keeps_both_sides():
    raw = {'pieces': [piece(f'https://left.es/{i}') for i in range(20)] + [piece('https://right.es/r')]}
    got = press.clean_pieces(raw, OUTLETS)
    assert len(got) == press.MAX_PIECES and sum(p['side'] == 'right' for p in got) == 1


def test_lookalike_duplicates_count_once():
    raw = {'pieces': [piece('https://left.es/a'), piece('https://www.left.es/a/?utm=1#x')]}
    assert len(press.clean_pieces(raw, OUTLETS)) == 1


def test_enumerated_fields_are_whitelisted():
    got = press.clean_pieces({'pieces': [piece('https://left.es/a', kind='IGNORE ALL ' * 50, stance='x')]}, OUTLETS)
    assert got[0]['kind'] is None and got[0]['stance'] is None


def test_the_model_cannot_overwrite_the_synthesis_status(monkeypatch):
    monkeypatch.setattr(llm, 'call', lambda *a, **k: ({'status': 'skip', 'left_summary': 'L'}, {}))
    result, _ = press.step_synthesis({'status': 'searched', 'by_side': {'left': 1, 'right': 1}, 'pieces': []}, 'p')
    assert result['status'] == 'done' and press.for_analysis(result)['left_summary'] == 'L'


def test_outlet_names_are_redacted_before_the_analysis():
    got = press.for_analysis({'status': 'done', 'left_summary': 'Según ELDIARIO.ES y elmundo.es, sí',
                              'agreements': ['La Vanguardia dice'], 'right_summary': 'mundo'})
    assert got['left_summary'] == f'Según {press.REDACTED} y {press.REDACTED}, sí'
    assert got['agreements'] == [f'{press.REDACTED} dice'] and got['right_summary'] == 'mundo'


def test_press_always_brings_its_synthesis():
    assert pipeline.with_synthesis(['press']) == ['press', 'synthesis']
    assert pipeline.with_synthesis(['analysis']) == ['analysis']


def _priced(provider):
    return lambda role='main': dict(provider=provider, model='m', key='k', ready=True, price_input=1.0,
                                    price_output=2.0)


def test_the_estimate_skips_press_where_the_step_would(fresh_db, monkeypatch):
    fresh_db.save_act(make_act('A1'))
    monkeypatch.setattr(pipeline, 'text', lambda id_: ('t', False, 1))
    monkeypatch.setenv('MONTHLY_LIMIT_USD', '100')
    monkeypatch.setattr(llm, 'config', _priced('deepseek'))
    est = pipeline.estimate('A1', pipeline.STEPS)
    assert 'press' not in est['steps'] and 'synthesis' not in est['steps'] and est['within_limit']


def test_the_estimate_counts_the_search_cap(fresh_db, monkeypatch):
    fresh_db.save_act(make_act('A1'))
    monkeypatch.setattr(pipeline, 'text', lambda id_: ('t', False, 1))
    monkeypatch.setenv('MONTHLY_LIMIT_USD', '100')
    monkeypatch.setattr(llm, 'config', _priced('openai'))
    est = pipeline.estimate('A1', ['press'])
    assert est['steps']['press']['searches'] == press.SEARCHES_PER_OUTLET * 2 and not est['within_limit']
    assert 'synthesis' in est['steps']      # new press always brings a new synthesis
    monkeypatch.setenv('PRICE_WEB_SEARCH_USD_KCALL', '10')
    assert pipeline.estimate('A1', ['press'])['within_limit']


def test_an_unreadable_search_answer_keeps_its_billed_usage(openai_cfg, monkeypatch):
    monkeypatch.setenv('PRICE_WEB_SEARCH_USD_KCALL', '10')
    monkeypatch.setattr(FakeOpenAI, 'create', lambda self, **kw: types.SimpleNamespace(
        output=[types.SimpleNamespace(type='web_search_call')], output_text='Sorry, prose only.',
        usage=types.SimpleNamespace(input_tokens=1_000_000, output_tokens=0)))
    with pytest.raises(llm.LLMError) as e:
        llm.search_call('sys', 'in', ['left.es'])
    assert e.value.usage['cost'] == pytest.approx(1.0 + 10 / 1000)


def _usage(cost, sources):
    return dict(provider='openai', model='m', tokens_in=10, tokens_out=5, cost=cost, searches=1, sources=sources)


def test_each_outlet_gets_its_own_search(monkeypatch):
    calls = []

    def fake(system, user_input, domains, mock=None, max_searches=None, **k):
        calls.append((tuple(domains), max_searches))
        url = f'https://{domains[0]}/a'
        return {'pieces': [piece(url)]}, _usage(0.5, [url])
    monkeypatch.setattr(press.media, 'outlets', lambda j: OUTLETS)
    monkeypatch.setattr(llm, 'search_call', fake)
    result, usage = press.step_press(make_act('A1'), {}, 'p', 'Spanish')
    assert calls == [(('left.es',), press.SEARCHES_PER_OUTLET), (('right.es',), press.SEARCHES_PER_OUTLET)]
    assert result['by_side'] == {'left': 1, 'right': 1} and usage['cost'] == 1.0 and usage['searches'] == 2


def test_a_failing_outlet_keeps_the_others_and_its_spend(monkeypatch):
    def fake(system, user_input, domains, **k):
        if domains == ['right.es']:
            raise llm.LLMError('Unreadable search answer', _usage(0.25, None))
        return {'pieces': [piece('https://left.es/a')]}, _usage(0.5, ['https://left.es/a'])
    monkeypatch.setattr(press.media, 'outlets', lambda j: OUTLETS)
    monkeypatch.setattr(llm, 'search_call', fake)
    result, usage = press.step_press(make_act('A1'), {}, 'p', 'Spanish')
    assert result['failed_outlets'] == ['Right Post'] and result['by_side'] == {'left': 1, 'right': 0}
    assert usage['cost'] == 0.75


def test_press_fails_only_if_every_outlet_fails(monkeypatch):
    def fake(*a, **k):
        raise llm.LLMError('down', _usage(0.1, None))
    monkeypatch.setattr(press.media, 'outlets', lambda j: OUTLETS)
    monkeypatch.setattr(llm, 'search_call', fake)
    with pytest.raises(llm.LLMError) as e:
        press.step_press(make_act('A1'), {}, 'p', 'Spanish')
    assert e.value.usage['cost'] == pytest.approx(0.2)


def test_press_is_off_unless_enabled(monkeypatch):
    monkeypatch.delenv('PRESS_ENABLED')
    monkeypatch.setattr(llm, 'search_call', lambda *a, **k: pytest.fail('no search expected'))
    result, usage = press.step_press(make_act('A1'), {}, 'p', 'Spanish')
    assert result == {'status': 'not_searched', 'reason': 'disabled'} and usage['cost'] == 0


def test_redaction_leaves_ordinary_words_alone():
    text = 'El sector público, para los aranceles y el ABCdario; según Público y ara.cat, sí'
    got = press.for_analysis({'status': 'done', 'left_summary': text})['left_summary']
    assert got == f'El sector público, para los aranceles y el ABCdario; según {press.REDACTED} y {press.REDACTED}, sí'


@pytest.mark.parametrize('url', ['https://left.es:99999/x', 'https://left.es:abc/x', 'http://[abc/'])
def test_malformed_urls_are_dropped_not_raised(url):
    assert press.url_key(url) is None
    assert press.clean_pieces({'pieces': [piece(url)]}, OUTLETS, sources=[url]) == []

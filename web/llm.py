"""Single interface call(system, user_input) -> (json, usage). Switching provider = editing web/.env.

Providers: anything compatible with the OpenAI API (OpenAI, DeepSeek, OpenRouter, an open model served with
vLLM/Ollama/llama.cpp…) plus «mock», which calls nobody and lets you try the web app for free.
"""
import json
import os
import sys
from pathlib import Path

ENV = Path(__file__).parent / '.env'


def _load_env():
    # Never under pytest (unless a test opts in with GOV_REVIEW_DOTENV=1), and never with GOV_REVIEW_DOTENV=0:
    # web/.env holds real keys and the real DATABASE_URL. This guard lives here, not in conftest, so it also holds
    # with `pytest --noconftest` or a runner that imports a test module on its own.
    flag = os.environ.get('GOV_REVIEW_DOTENV')
    if flag == '0' or ('pytest' in sys.modules and flag != '1'):
        return
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

PRESETS = {
    'deepseek': dict(base_url='https://api.deepseek.com', key='DEEPSEEK_API_KEY', model='deepseek-chat'),
    'openai': dict(base_url=None, key='OPENAI_API_KEY', model=None),
    'openrouter': dict(base_url='https://openrouter.ai/api/v1', key='OPENROUTER_API_KEY', model=None),
    'local': dict(base_url=os.environ.get('LOCAL_BASE_URL', 'http://localhost:11434/v1'), key=None, model=None),
}
ROLES = ('main', 'audit')


def env_float(name, default=None):
    v = os.environ.get(name)
    try:
        return float(v) if v not in (None, '') else default
    except ValueError:
        return default


def config(role='main'):
    """role: 'main' (facts, analysis) or 'audit' (should be a different model)."""
    suffix = '_AUDIT' if role == 'audit' else ''
    provider = os.environ.get('PROVIDER' + suffix) or os.environ.get('PROVIDER') or ''
    if not provider:
        if os.environ.get('DEEPSEEK_API_KEY'):
            provider = 'deepseek'
        else:
            provider = 'openai' if os.environ.get('OPENAI_API_KEY') else 'mock'
    if provider == 'mock':
        return dict(provider='mock', model='mock', ready=True, price_input=0, price_output=0)
    p = PRESETS.get(provider)
    if not p:
        return dict(provider=provider, model=None, ready=False, reason=f'Unknown provider: {provider}')
    model = os.environ.get('MODEL' + suffix) or os.environ.get('MODEL') or p['model']
    key = os.environ.get(p['key']) if p['key'] else 'not-needed'
    ready = bool(model and key)
    reason = None if ready else ('Missing ' + (p['key'] if not key else 'MODEL' + suffix) + ' in web/.env')
    return dict(provider=provider, model=model, base_url=p['base_url'], key=key, ready=ready, reason=reason,
                price_input=env_float('PRICE_INPUT_USD_MTOK' + suffix, env_float('PRICE_INPUT_USD_MTOK')),
                price_output=env_float('PRICE_OUTPUT_USD_MTOK' + suffix, env_float('PRICE_OUTPUT_USD_MTOK')))


def public(role='main'):
    c = config(role)
    return {k: c.get(k) for k in ('provider', 'model', 'ready', 'reason', 'price_input', 'price_output')}


def cost(cfg, tokens_in, tokens_out):
    if cfg['provider'] == 'mock':
        return 0.0
    if cfg.get('price_input') is None or cfg.get('price_output') is None:
        return None
    return tokens_in / 1e6 * cfg['price_input'] + tokens_out / 1e6 * cfg['price_output']


class LLMError(Exception):
    pass


def _create(client, cfg, messages, max_tokens):
    """Calls chat.completions adapting parameters: OpenAI reasoning models want max_completion_tokens and
    reject temperature; DeepSeek and other compatible servers use max_tokens."""
    import openai
    kw = dict(model=cfg['model'], messages=messages, response_format={'type': 'json_object'}, temperature=0.2)
    kw['max_completion_tokens' if cfg['provider'] == 'openai' else 'max_tokens'] = max_tokens
    effort = os.environ.get('REASONING_EFFORT')  # low | medium | high (reasoning models only)
    if effort:
        kw['reasoning_effort'] = effort
    for _ in range(3):
        try:
            return client.chat.completions.create(**kw)
        except openai.BadRequestError as e:
            msg = str(e)
            if 'temperature' in msg and 'temperature' in kw:
                kw.pop('temperature')
                continue
            if 'reasoning_effort' in msg and 'reasoning_effort' in kw:
                kw.pop('reasoning_effort')
                continue
            if "'max_tokens'" in msg and 'max_tokens' in kw:
                kw['max_completion_tokens'] = kw.pop('max_tokens')
                continue
            raise
    return client.chat.completions.create(**kw)


def call(system, user_input, role='main', mock=None, max_tokens=8000):
    """Returns (json_object, dict(provider, model, tokens_in, tokens_out, cost)). Retries once on invalid JSON."""
    cfg = config(role)
    if not cfg['ready']:
        raise LLMError(cfg.get('reason') or 'Provider not configured')
    if cfg['provider'] == 'mock':
        obj = mock() if mock else {}
        return obj, dict(provider='mock', model='mock', tokens_in=len(system + user_input) // 4,
                         tokens_out=len(json.dumps(obj)) // 4, cost=0.0)

    from openai import OpenAI
    client = OpenAI(api_key=cfg['key'], base_url=cfg['base_url']) if cfg['base_url'] else OpenAI(api_key=cfg['key'])
    messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_input}]
    tin = tout = 0
    for _ in range(2):
        r = _create(client, cfg, messages, max_tokens)
        tin += r.usage.prompt_tokens if r.usage else 0
        tout += r.usage.completion_tokens if r.usage else 0
        text = r.choices[0].message.content or ''
        try:
            obj = json.loads(text)
            return obj, dict(provider=cfg['provider'], model=cfg['model'], tokens_in=tin, tokens_out=tout,
                             cost=cost(cfg, tin, tout))
        except json.JSONDecodeError as e:
            retry = f'The answer is not valid JSON ({e}). Return only the JSON object.'
            messages += [{'role': 'assistant', 'content': text[:4000]}, {'role': 'user', 'content': retry}]
    raise LLMError('The model did not return valid JSON after two attempts')

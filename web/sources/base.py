"""Building blocks shared by every source adapter.

An adapter turns a source (official gazette, API, dataset) into acts with a common schema:

  id               globally unique, with the source prefix (BOE-A-…, DOGC-…, CIDO-…)
  source           source id in sources.yaml
  jurisdiction     hierarchical code (ES, ES-CT…)
  level            supranational | national | regional | local
  issuer           who adopts it (ministry, regional government, city council…)
  pub_date, title, act_type, stage, lang, official_number, url_html, url_text, url_pdf, eli
  priority         high | medium | low | hidden (from the rules in sources.yaml)
  extra            dict with source-specific data

Downloaded documents are untrusted data: we only extract text, nothing is ever executed.
"""
import hashlib
import html
import io
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / 'data'
CACHE = DATA / 'cache'
USER_AGENT = 'gov-review/0.2 (open data reader)'


def get(url, accept=None, retries=2, timeout=40):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, **({'Accept': accept} if accept else {})})
    for i in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == retries:
                raise
        except urllib.error.URLError:
            if i == retries:
                raise
        time.sleep(1.5 * (i + 1))


def cached(name, fetch):
    """Stores the result in data/cache/<name>. Nothing is stored if fetch returns None."""
    p = CACHE / name
    if p.exists():
        return p.read_bytes()
    data = fetch()
    if data is not None:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        _trim_cache()
    return data


def _trim_cache():
    """With CACHE_MAX_MB set, deletes the oldest cached files above that size. On Cloud Run the disk is memory,
    so an unbounded cache would end up killing the instance."""
    limit = float(os.environ.get('CACHE_MAX_MB') or 0) * 1e6
    if not limit:
        return
    files = [(f.stat().st_mtime, f.stat().st_size, f) for f in CACHE.rglob('*') if f.is_file()]
    total = sum(size for _, size, _ in files)
    for _, size, f in sorted(files, key=lambda x: x[0]):
        if total <= limit:
            break
        f.unlink(missing_ok=True)
        total -= size


def cache_key(url):
    return hashlib.sha1(url.encode()).hexdigest()[:16]


def as_list(x):
    return x if isinstance(x, list) else ([x] if x else [])


def subfield(d, path):
    """subfield({'a': {'url': 'x'}}, 'a.url') -> 'x'"""
    for k in path.split('.'):
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


# ---------- configurable priority ----------

def priority(act, rules, default='low'):
    for r in rules or []:
        v = str(act.get(r['field']) or '')
        if 'in' in r and v in r['in']:
            return r['priority']
        if 'not_in' in r and v and v not in r['not_in']:
            return r['priority']
        if 'regex' in r and re.search(r['regex'], v, re.I):
            return r['priority']
    return default


# ---------- text extraction ----------

def pdf_text(raw):
    import logging
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(raw))
    return '\n'.join((p.extract_text() or '') for p in r.pages)


def html_text(raw):
    t = raw.decode('utf-8', errors='replace')
    t = re.sub(r'(?is)<(script|style|nav|header|footer|noscript)\b.*?</\1>', ' ', t)
    t = re.sub(r'(?i)<(br|/p|/div|/li|/h\d|/tr)\b[^>]*>', '\n', t)
    t = re.sub(r'<[^>]+>', ' ', t)
    t = html.unescape(t)
    return '\n'.join(s for s in (re.sub(r'[ \t\xa0]+', ' ', line).strip() for line in t.splitlines()) if s)


def _akoma_ntoso_lines(block, local):
    """Headings (as '## …') and paragraphs of one Akoma Ntoso block, in document order."""
    for el in block.iter():
        tag = local(el.tag)
        if tag not in ('heading', 'num', 'docTitle', 'p'):
            continue
        s = re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()
        if s:
            yield s if tag == 'p' else '## ' + s


def akoma_ntoso_text(raw):
    """Akoma Ntoso (OASIS standard for legal texts: DOGC, EUR-Lex, several parliaments)."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(raw)
    local = lambda tag: tag.rsplit('}', 1)[-1]
    body = next((e for e in root.iter() if local(e.tag) in ('body', 'mainBody')), root)
    front = [e for e in root.iter() if local(e.tag) in ('preface', 'preamble')]
    lines = [line for block in front + [body] for line in _akoma_ntoso_lines(block, local)]
    if not lines:
        # DOGC variant: the text comes as escaped HTML inside an attribute of <content>.
        for el in body.iter():
            for v in el.attrib.values():
                if '<p' in v or '<div' in v:
                    lines.append(html_text(v.encode()))
    return '\n'.join(lines)


def downloaded_text(raw, fmt=None):
    """Detects the format when it is not given."""
    if not raw:
        return ''
    if fmt == 'akoma_ntoso' or (fmt is None and b'akomaNtoso' in raw[:2000]):
        return akoma_ntoso_text(raw)
    if fmt == 'pdf' or raw[:5] == b'%PDF-':
        return pdf_text(raw)
    return html_text(raw)


class Source:
    """Base class for adapters. Each subclass implements list_acts() and, if needed, text()."""

    def __init__(self, conf):
        self.conf = conf
        self.id = conf['id']
        self.c = conf.get('config', {})

    def make_act(self, **kw):
        a = dict(source=self.id, jurisdiction=self.conf['jurisdiction'], level=self.conf['level'],
                 lang=self.conf.get('lang'), issuer='', act_type='', stage='', official_number='', url_html='',
                 url_text='', url_pdf='', eli='', department='', origin='', subjects=[], extra={})
        a.update(kw)
        a['priority'] = priority(a, self.conf.get('priority'), self.conf.get('default_priority', 'low'))
        return a

    def list_acts(self, since, until):
        """Yields acts (dicts with the common schema) published between two dates (date), both included."""
        raise NotImplementedError

    def text(self, act):
        url = act.get('url_text') or act.get('url_pdf') or act.get('url_html')
        if not url:
            return ''
        raw = cached(f"text/{self.id}/{cache_key(url)}", lambda: get(url))
        return downloaded_text(raw, self.c.get('text_format'))

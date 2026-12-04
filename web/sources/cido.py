"""Adapter for the CIDO API (Diputació de Barcelona): notices of local regulations from the 947 municipalities
of Catalonia, with their procedural stage (initial approval, final approval…) and a link to the gazette.

API quirks (checked on 2026-12-04):
- «include=normativa-local» returns 404 if any notice on the page points to a file that no longer exists,
  and does not paginate past the first page. So notices are listed without include, and their files are then
  requested in batches of ids, splitting the batch in two when it fails.
- Some titles arrive double-encoded in UTF-8 («AprovaciÃ³»): they are repaired.
"""
import html
import json
import re
import urllib.error
import urllib.parse

from .base import Source, cache_key, cached, downloaded_text, get


def _repair(s):
    s = html.unescape(s or '').strip(' \n">')
    if 'Ã' in s or 'Â' in s:
        try:
            s = s.encode('latin-1').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return re.sub(r'\s+', ' ', s).strip()


class Cido(Source):

    def _json(self, q):
        try:
            raw = get(self.c['url'] + '?' + urllib.parse.urlencode(q), retries=0)
        except urllib.error.HTTPError:
            return None
        if raw is None:
            return None
        d = json.loads(raw)
        return None if d.get('errors') else d

    def _files(self, ids):
        """{notice_id: file attributes}. Splits the batch when the API fails because of a broken file."""
        out = {}
        if not ids:
            return out
        d = self._json({'filter[id]': ','.join(ids), 'page[limit]': len(ids), 'include': 'normativa-local'})
        if d is None:
            if len(ids) == 1:
                return out
            m = len(ids) // 2
            return {**self._files(ids[:m]), **self._files(ids[m:])}
        parents = {i['id']: i['attributes'] for i in d.get('included', [])}
        for r in d.get('data', []):
            rel = ((r.get('relationships') or {}).get('normativa-local') or {}).get('data') or {}
            if rel.get('id') in parents:
                out[r['id']] = dict(parents[rel['id']], id=rel['id'])
        return out

    def list_acts(self, since, until):
        notices, offset, page = [], 0, int(self.c.get('page_size', 500))
        while True:
            d = self._json({'filter[dataPublicacio][GE]': since.isoformat(),
                            'filter[dataPublicacio][LE]': until.isoformat(),
                            'page[limit]': page, 'page[offset]': offset}) or {}
            rows = d.get('data', [])
            notices += rows
            if len(rows) < page:
                break
            offset += page
        batch = int(self.c.get('file_batch_size', 100))
        files = {}
        for i in range(0, len(notices), batch):
            files.update(self._files([r['id'] for r in notices[i:i + batch]]))
        for r in notices:
            a = r['attributes']
            f = files.get(r['id'], {})
            url = a.get('urlHtml') or a.get('urlPdf') or ''
            yield self.make_act(
                id=f"{self.c.get('id_prefix', 'CIDO')}-{r['id']}", local_id=r['id'], pub_date=a['dataPublicacio'],
                title=_repair(a.get('resum')), issuer=_repair(f.get('institucioDesenvolupat') or a.get('anunciant')),
                act_type=a.get('butlleti') or '', stage=a.get('fase') or '', file_title=_repair(f.get('titol')),
                url_html=url, url_pdf=a.get('urlPdf') or '', official_number=str(a.get('numButlleti') or ''),
                extra={'has_text': a.get('conteText'), 'cido_file_url': f.get('urlCido'), 'file_id': f.get('id'),
                       'gazette': a.get('butlleti')})

    def text(self, act):
        url = act.get('url_pdf') or act.get('url_html') or ''
        host = urllib.parse.urlparse(url).netloc
        rule = (self.c.get('text_by_host') or {}).get(host)
        if rule:
            m = re.search(rule['id_regex'], url)
            if m:
                url = rule['pdf'].format(id=m.group(1))
        if not url:
            return ''
        raw = cached(f'text/{self.id}/{cache_key(url)}', lambda: get(url))
        return downloaded_text(raw)

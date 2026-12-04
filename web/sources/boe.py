"""BOE adapter (Spain's official state gazette): daily summary by section, metadata and XML text."""
import datetime as dt
import json
import re
import xml.etree.ElementTree as ET

from .base import Source, as_list, cached, get

HEADINGS = re.compile(r'articulo|capitulo|titulo|seccion|centro_negrita|anexo')


def _items(node):
    if isinstance(node, dict):
        if 'identificador' in node and 'titulo' in node:
            yield node
        for v in node.values():
            yield from _items(v)
    elif isinstance(node, list):
        for v in node:
            yield from _items(v)


class Boe(Source):

    def _summary(self, date):
        url = self.c['summary_url'].format(date=date)
        fetch = lambda: get(url, 'application/json')
        # Today's summary may not exist yet: it is not cached.
        raw = cached(f'sumario/{date:%Y%m%d}.json', fetch) if date < dt.date.today() else fetch()
        if not raw:
            return []
        data = json.loads(raw)
        out = []
        for issue in as_list(data['data']['sumario']['diario']):
            for sec in as_list(issue.get('seccion')):
                if sec.get('codigo') not in self.c.get('sections', ['1']):
                    continue
                for dep in as_list(sec.get('departamento')):
                    for it in _items(dep):
                        out.append(dict(id=it['identificador'], title=it['titulo'], department=dep.get('nombre', '')))
        return out

    def _xml(self, id_):
        raw = cached(f'xml/{id_}.xml', lambda: get(self.c['xml_url'].format(id=id_)))
        if not raw:
            raise ValueError(f'Could not download {id_}')
        return ET.fromstring(raw)

    def _metadata(self, id_):
        doc = self._xml(id_)
        m = doc.find('metadatos')
        g = lambda tag: (m.findtext(tag) or '').strip()
        return dict(act_type=g('rango'), origin=g('origen_legislativo'), official_number=g('numero_oficial'),
                    url_pdf=('https://www.boe.es' + g('url_pdf')) if g('url_pdf').startswith('/') else g('url_pdf'),
                    eli=g('url_eli'), subjects=[x.text for x in doc.findall('analisis/materias/materia') if x.text])

    def list_acts(self, since, until):
        d = since
        while d <= until:
            for it in self._summary(d):
                try:
                    m = self._metadata(it['id'])
                except Exception as e:  # one failing act does not stop the rest
                    m = dict(act_type='?', origin='?', extra={'error': str(e)})
                yield self.make_act(id=it['id'], local_id=it['id'], pub_date=d.isoformat(), title=it['title'],
                                    issuer=it['department'], department=it['department'],
                                    url_html=self.c['html_url'].format(id=it['id']), **m)
            d += dt.timedelta(days=1)

    def text(self, act):
        t = self._xml(act['local_id'] or act['id']).find('texto')
        if t is None:
            return ''
        lines = []
        for el in t.iter():
            if el.tag not in ('p', 'h4', 'h5', 'h3', 'td'):
                continue
            s = re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()
            if s:
                lines.append(('## ' + s) if HEADINGS.search(el.get('class', '')) else s)
        return '\n'.join(lines)

"""Generic adapter for Socrata datasets (SODA API), widely used by regional and city governments
(Generalitat de Catalunya, New York, Chicago…). The field mapping lives in sources.yaml."""
import json
import urllib.parse

from .base import Source, get, subfield


class Socrata(Source):

    def list_acts(self, since, until):
        df = self.c['date_field']
        fields = self.c['fields']
        offset, page = 0, int(self.c.get('page_size', 1000))
        while True:
            q = {'$where': f"{df} >= '{since.isoformat()}T00:00:00' AND {df} <= '{until.isoformat()}T23:59:59'",
                 '$order': f'{df} DESC', '$limit': page, '$offset': offset}
            rows = json.loads(get(self.c['url'] + '?' + urllib.parse.urlencode(q)) or b'[]')
            for r in rows:
                v = {k: subfield(r, path) for k, path in fields.items()}
                lid = str(v.pop('local_id'))
                yield self.make_act(id=f"{self.c.get('id_prefix', self.id.upper())}-{lid}", local_id=lid,
                                    pub_date=str(r.get(df, ''))[:10], issuer=self.conf.get('issuer', self.conf['name']),
                                    **{k: (x or '') for k, x in v.items()})
            if len(rows) < page:
                break
            offset += page

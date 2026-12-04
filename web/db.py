"""Local SQLite store (web/data/gov.db). Single user, no server."""
import json
import sqlite3
import threading
from pathlib import Path

PATH = Path(__file__).parent / 'data' / 'gov.db'
_lock = threading.Lock()

SCHEMA = """
create table if not exists acts(
  id text primary key, source text default 'boe', local_id text, jurisdiction text default 'ES',
  level text default 'national', issuer text, pub_date text, title text, department text, act_type text,
  origin text, stage text, file_title text, lang text default 'es', priority text, official_number text,
  url_html text, url_text text, url_pdf text, eli text, subjects text, extra text,
  status text default 'not_analyzed', created text default (datetime('now'))
);
create table if not exists steps(
  id integer primary key autoincrement, act_id text, step text, provider text, model text,
  result text, error text, input_tokens integer, output_tokens integer, cost_usd real,
  created text default (datetime('now'))
);
create table if not exists reviews(
  act_id text primary key, status text, note text, updated text default (datetime('now'))
);
create index if not exists steps_act on steps(act_id, step);
create index if not exists acts_filter on acts(source, level, issuer, pub_date);
"""

FIELDS = ['id', 'source', 'local_id', 'jurisdiction', 'level', 'issuer', 'pub_date', 'title', 'department',
          'act_type', 'origin', 'stage', 'file_title', 'lang', 'priority', 'official_number', 'url_html',
          'url_text', 'url_pdf', 'eli', 'subjects', 'extra']
JSON_FIELDS = {'subjects': list, 'extra': dict}
PRIORITY_ORDER = "case priority when 'high' then 0 when 'medium' then 1 when 'low' then 2 else 3 end"


def connect():
    PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock, connect() as c:
        c.executescript(SCHEMA)


def save_act(a):
    row = [json.dumps(a.get(k) or JSON_FIELDS[k](), ensure_ascii=False) if k in JSON_FIELDS else (a.get(k) or '')
           for k in FIELDS]
    with _lock, connect() as c:
        c.execute(f"""insert into acts({','.join(FIELDS)}) values({','.join('?' * len(FIELDS))})
                      on conflict(id) do update set {', '.join(f'{k}=excluded.{k}' for k in FIELDS if k != 'id')}""", row)


def exists(id_):
    with connect() as c:
        return c.execute('select 1 from acts where id=?', (id_,)).fetchone() is not None


def list_acts(priorities=None, source=None, level=None, jurisdiction=None, issuer=None, search=None, limit=500):
    q = 'select * from acts where 1=1'
    args = []
    if priorities:
        q += ' and priority in (%s)' % ','.join('?' * len(priorities))
        args += list(priorities)
    for col, v in (('source', source), ('level', level), ('issuer', issuer)):
        if v:
            q += f' and {col}=?'
            args.append(v)
    if jurisdiction:                       # includes child jurisdictions (ES includes ES-CT)
        q += ' and (jurisdiction=? or jurisdiction like ?)'
        args += [jurisdiction, jurisdiction + '-%']
    if search:
        q += ' and (title like ? or issuer like ? or file_title like ?)'
        args += ['%' + search + '%'] * 3
    q += f' order by pub_date desc, {PRIORITY_ORDER}, id desc limit ?'
    with connect() as c:
        rows = [dict(r) for r in c.execute(q, args + [limit])]
        costs = {r['act_id']: r['c'] for r in c.execute('select act_id, sum(cost_usd) c from steps group by act_id')}
        reviews = {r['act_id']: r['status'] for r in c.execute('select act_id, status from reviews')}
    for r in rows:
        r['cost_usd'] = costs.get(r['id'])
        r['review'] = reviews.get(r['id'], 'pending')
    return rows


def get_act(id_):
    with connect() as c:
        r = c.execute('select * from acts where id=?', (id_,)).fetchone()
        if not r:
            return None
        a = dict(r)
        for k, empty in JSON_FIELDS.items():
            a[k] = json.loads(a.get(k) or json.dumps(empty()))
        steps = {}
        for s in c.execute('select * from steps where act_id=? order by id', (id_,)):
            s = dict(s)
            s['result'] = json.loads(s['result']) if s['result'] else None
            steps[s['step']] = s          # the latest run of each step wins
        a['steps'] = steps
        rv = c.execute('select * from reviews where act_id=?', (id_,)).fetchone()
        a['review'] = dict(rv) if rv else {'status': 'pending', 'note': ''}
    return a


def set_status(id_, value):
    with _lock, connect() as c:
        c.execute('update acts set status=? where id=?', (value, id_))


def save_step(act_id, step, provider, model, result=None, error=None, tokens_in=0, tokens_out=0, cost=None):
    with _lock, connect() as c:
        c.execute("""insert into steps(act_id, step, provider, model, result, error, input_tokens, output_tokens, cost_usd)
                     values(?,?,?,?,?,?,?,?,?)""",
                  (act_id, step, provider, model, json.dumps(result, ensure_ascii=False) if result is not None else None,
                   error, tokens_in, tokens_out, cost))


def month_spend():
    with connect() as c:
        r = c.execute("""select coalesce(sum(cost_usd),0) usd, coalesce(sum(input_tokens),0) tokens_in,
                         coalesce(sum(output_tokens),0) tokens_out from steps
                         where provider not in ('mock','code') and created >= date('now','start of month')""").fetchone()
    return dict(r)


def save_review(act_id, status, note):
    with _lock, connect() as c:
        c.execute("""insert into reviews(act_id, status, note) values(?,?,?)
                     on conflict(act_id) do update set status=excluded.status, note=excluded.note, updated=datetime('now')""",
                  (act_id, status, note))


def issuers(level='local'):
    """Issuers with stored acts, for the city selector."""
    with connect() as c:
        return [dict(r) for r in c.execute("""select issuer, jurisdiction, count(*) n from acts
                                              where level=? and issuer!='' group by issuer, jurisdiction
                                              order by issuer""", (level,))]

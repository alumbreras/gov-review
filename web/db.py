"""Storage: PostgreSQL when DATABASE_URL is set (deployment, local Docker), otherwise SQLite in web/data/gov.db
(zero-setup local use). Both backends share the same tables and the same functions."""
import datetime as dt
import json
import os
import sqlite3
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

DEFAULT_PATH = Path(__file__).parent / 'data' / 'gov.db'
PATH = DEFAULT_PATH
_lock = threading.Lock()     # SQLite allows a single writer
_pool = None

SCHEMA_SQLITE = """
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

SCHEMA_PG = """
create table if not exists acts(
  id text primary key, source text default 'boe', local_id text, jurisdiction text default 'ES',
  level text default 'national', issuer text, pub_date text, title text, department text, act_type text,
  origin text, stage text, file_title text, lang text default 'es', priority text, official_number text,
  url_html text, url_text text, url_pdf text, eli text, subjects text, extra text,
  status text default 'not_analyzed', created timestamptz default now()
);
create table if not exists steps(
  id bigserial primary key, act_id text, step text, provider text, model text,
  result text, error text, input_tokens integer, output_tokens integer, cost_usd double precision,
  created timestamptz default now()
);
create table if not exists reviews(
  act_id text primary key, status text, note text, updated timestamptz default now()
);
create index if not exists steps_act on steps(act_id, step);
create index if not exists acts_filter on acts(source, level, issuer, pub_date);
create index if not exists acts_order on acts(pub_date desc);
"""

FIELDS = ['id', 'source', 'local_id', 'jurisdiction', 'level', 'issuer', 'pub_date', 'title', 'department',
          'act_type', 'origin', 'stage', 'file_title', 'lang', 'priority', 'official_number', 'url_html',
          'url_text', 'url_pdf', 'eli', 'subjects', 'extra']
JSON_FIELDS = {'subjects': list, 'extra': dict}
PRIORITY_ORDER = "case priority when 'high' then 0 when 'medium' then 1 when 'low' then 2 else 3 end"


def is_pg():
    # Under pytest, never PostgreSQL unless a test opts in explicitly: a test must not write to a real database
    # even if DATABASE_URL leaked into the environment (see CLAUDE.md, «Testing lessons»).
    if 'pytest' in sys.modules and os.environ.get('GOV_REVIEW_TEST_PG') != '1':
        return False
    return os.environ.get('DATABASE_URL', '').startswith(('postgres://', 'postgresql://'))


def backend():
    return 'postgresql' if is_pg() else 'sqlite'


def _get_pool():
    global _pool
    with _lock:
        if _pool is None:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            # check: test each connection before handing it out (Cloud SQL restarts leave dead ones in the pool)
            _pool = ConnectionPool(os.environ['DATABASE_URL'], min_size=1,
                                   max_size=int(os.environ.get('DB_POOL_MAX', '3')),
                                   kwargs={'row_factory': dict_row}, check=ConnectionPool.check_connection,
                                   open=True)
    return _pool


@contextmanager
def connect(write=False):
    """One transaction: commits on success, rolls back on error."""
    if is_pg():
        with _get_pool().connection() as c:
            yield c
        return
    if PATH == DEFAULT_PATH and 'pytest' in sys.modules:
        raise RuntimeError('refusing to use web/data/gov.db under pytest: point db.PATH at a temporary file')
    PATH.parent.mkdir(parents=True, exist_ok=True)
    if write:
        _lock.acquire()
    try:
        c = sqlite3.connect(PATH, check_same_thread=False)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()
    finally:
        if write:
            _lock.release()


def _sql(q):
    return q.replace('?', '%s') if is_pg() else q


def _row(r):
    """Plain dict, with timestamps as 'YYYY-MM-DD HH:MM:SS' (UTC) on both backends."""
    if r is None:
        return None
    d = dict(r)
    for k, v in d.items():
        if isinstance(v, dt.datetime):
            d[k] = v.astimezone(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    return d


def _all(c, q, args=()):
    return [_row(r) for r in c.execute(_sql(q), args).fetchall()]


def _one(c, q, args=()):
    return _row(c.execute(_sql(q), args).fetchone())


def _now():
    return 'now()' if is_pg() else "datetime('now')"


def init():
    if is_pg():
        with connect(write=True) as c:
            c.execute(SCHEMA_PG)
    else:
        with connect(write=True) as c:
            c.executescript(SCHEMA_SQLITE)


def close():
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def save_act(a):
    row = [json.dumps(a.get(k) or JSON_FIELDS[k](), ensure_ascii=False) if k in JSON_FIELDS else (a.get(k) or '')
           for k in FIELDS]
    with connect(write=True) as c:
        updates = ', '.join(f'{k}=excluded.{k}' for k in FIELDS if k != 'id')
        c.execute(_sql(f"""insert into acts({','.join(FIELDS)}) values({','.join('?' * len(FIELDS))})
                           on conflict(id) do update set {updates}"""),
                  row)


def exists(id_):
    with connect() as c:
        return _one(c, 'select 1 as x from acts where id=?', (id_,)) is not None


def _like_literal(s):
    """Escapes LIKE wildcards in user input (used with escape '\\'), so '_' and '%' match themselves."""
    return s.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def list_acts(priorities=None, source=None, level=None, jurisdiction=None, issuer=None, search=None, limit=500):
    q = 'select * from acts where 1=1'
    args = []
    if priorities:
        q += f" and priority in ({','.join('?' * len(priorities))})"
        args += list(priorities)
    for col, v in (('source', source), ('level', level), ('issuer', issuer)):
        if v:
            q += f' and {col}=?'
            args.append(v)
    if jurisdiction:                       # includes child jurisdictions (ES includes ES-CT)
        q += " and (jurisdiction=? or jurisdiction like ? escape '\\')"
        args += [jurisdiction, _like_literal(jurisdiction) + '-%']
    if search:
        like = 'ilike' if is_pg() else 'like'      # SQLite LIKE is already case-insensitive for ASCII
        q += ''.join(f" {'and (' if i == 0 else 'or'} {col} {like} ? escape '\\'"
                     for i, col in enumerate(('title', 'issuer', 'file_title'))) + ')'
        args += ['%' + _like_literal(search) + '%'] * 3
    q += f' order by pub_date desc, {PRIORITY_ORDER}, id desc limit ?'
    with connect() as c:
        rows = _all(c, q, args + [limit])
        ids = [r['id'] for r in rows]
        costs, reviews = {}, {}
        if ids:
            marks = ','.join('?' * len(ids))
            cost_rows = _all(c, f'select act_id, sum(cost_usd) c from steps where act_id in ({marks}) group by act_id',
                             ids)
            costs = {r['act_id']: (round(r['c'], 6) if r['c'] is not None else None) for r in cost_rows}
            reviews = {r['act_id']: r['status'] for r in
                       _all(c, f'select act_id, status from reviews where act_id in ({marks})', ids)}
    for r in rows:
        r['cost_usd'] = costs.get(r['id'])
        r['review'] = reviews.get(r['id'], 'pending')
    return rows


def get_act(id_):
    with connect() as c:
        a = _one(c, 'select * from acts where id=?', (id_,))
        if not a:
            return None
        for k, empty in JSON_FIELDS.items():
            a[k] = json.loads(a.get(k) or json.dumps(empty()))
        steps = {}
        for s in _all(c, 'select * from steps where act_id=? order by id', (id_,)):
            s['result'] = json.loads(s['result']) if s['result'] else None
            steps[s['step']] = s          # the latest run of each step wins
        a['steps'] = steps
        a['review'] = _one(c, 'select * from reviews where act_id=?', (id_,)) or {'status': 'pending', 'note': ''}
    return a


def reset_interrupted():
    """At startup: an analysis still marked as running was cut off by a restart (redeploy, scale to zero, crash).
    Mark it as an error so it can be run again instead of answering 409 forever."""
    with connect(write=True) as c:
        c.execute(_sql("update acts set status='error:interrupted' where status like ?"), ('analyzing%',))


def set_status(id_, value):
    with connect(write=True) as c:
        c.execute(_sql('update acts set status=? where id=?'), (value, id_))


def save_step(act_id, step, provider, model, result=None, error=None, tokens_in=0, tokens_out=0, cost=None):
    with connect(write=True) as c:
        c.execute(_sql("""insert into steps(act_id, step, provider, model, result, error, input_tokens, output_tokens,
                          cost_usd) values(?,?,?,?,?,?,?,?,?)"""),
                  (act_id, step, provider, model,
                   json.dumps(result, ensure_ascii=False) if result is not None else None,
                   error, tokens_in, tokens_out, cost))


def month_spend():
    start = dt.datetime.now(dt.timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with connect() as c:
        r = _one(c, """select coalesce(sum(cost_usd),0) usd, coalesce(sum(input_tokens),0) tokens_in,
                       coalesce(sum(output_tokens),0) tokens_out from steps
                       where provider not in ('mock','code') and created >= ?""",
                 (start if is_pg() else start.strftime('%Y-%m-%d %H:%M:%S'),))
    return {k: (round(float(v), 6) if k == 'usd' else int(v)) for k, v in r.items()}


def save_review(act_id, status, note):
    with connect(write=True) as c:
        c.execute(_sql(f"""insert into reviews(act_id, status, note) values(?,?,?)
                           on conflict(act_id) do update set status=excluded.status, note=excluded.note,
                           updated={_now()}"""),
                  (act_id, status, note))


def issuers(level='local'):
    """Issuers with stored acts, for the city selector."""
    with connect() as c:
        return _all(c, """select issuer, jurisdiction, count(*) n from acts
                          where level=? and issuer!='' group by issuer, jurisdiction
                          order by issuer""", (level,))

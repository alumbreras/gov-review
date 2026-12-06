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
create table if not exists runs(
  id integer primary key autoincrement, act_id text not null, lang text not null, version integer not null,
  owner text default 'platform', trigger text, status text default 'running', error text,
  created text default (datetime('now')), finished text, unique(act_id, lang, version)
);
create table if not exists embeddings(
  act_id text not null, model text not null, text_hash text, vector text, tokens integer, cost_usd real,
  created text default (datetime('now')), primary key(act_id, model)
);
create table if not exists layout(act_id text primary key, model text, x real, y real);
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
create table if not exists runs(
  id bigserial primary key, act_id text not null, lang text not null, version integer not null,
  owner text default 'platform', trigger text, status text default 'running', error text,
  created timestamptz default now(), finished timestamptz, unique(act_id, lang, version)
);
create table if not exists embeddings(
  act_id text not null, model text not null, text_hash text, vector text, tokens integer, cost_usd double precision,
  created timestamptz default now(), primary key(act_id, model)
);
create table if not exists layout(act_id text primary key, model text, x double precision, y double precision);
create index if not exists steps_act on steps(act_id, step);
create index if not exists acts_filter on acts(source, level, issuer, pub_date);
create index if not exists acts_order on acts(pub_date desc);
"""

FIELDS = ['id', 'source', 'local_id', 'jurisdiction', 'level', 'issuer', 'pub_date', 'title', 'department',
          'act_type', 'origin', 'stage', 'file_title', 'lang', 'priority', 'official_number', 'url_html',
          'url_text', 'url_pdf', 'eli', 'subjects', 'extra']
JSON_FIELDS = {'subjects': list, 'extra': dict}
OWN_STEPS = ('verification', 'error')    # computed per version: never inherited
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


def init(legacy_lang='en'):
    """Creates the tables and migrates older databases. legacy_lang: the language given to analyses stored
    before runs existed (the instance's output language at the time of the migration)."""
    with connect(write=True) as c:
        if is_pg():
            # One init at a time (a rollout starts two revisions; migrate_sqlite.py may run alongside): released
            # at commit. Also avoids the pg_type race of concurrent «create table if not exists».
            c.execute('select pg_advisory_xact_lock(8172001)')
            c.execute(SCHEMA_PG)
            c.execute('alter table steps add column if not exists run_id bigint')
        else:
            c.executescript(SCHEMA_SQLITE)
            if 'run_id' not in {r['name'] for r in c.execute('pragma table_info(steps)').fetchall()}:
                c.execute('alter table steps add column run_id integer')
        c.execute('create index if not exists steps_run on steps(run_id)')
        _backfill_runs(c, legacy_lang)


def _backfill_runs(c, lang):
    """Steps saved before runs existed become version 1 of their act, only for acts with no runs at all: an
    older analysis must never become a newer version than real runs. All in SQL, so timestamps keep their
    type on PostgreSQL. Idempotent."""
    c.execute(_sql("""insert into runs(act_id, lang, version, trigger, status, created, finished)
                      select s.act_id, ?, 1, 'legacy', 'done', min(s.created), min(s.created)
                      from steps s where s.run_id is null
                        and not exists (select 1 from runs r where r.act_id = s.act_id)
                      group by s.act_id"""), (lang,))
    c.execute(_sql("""update steps set run_id = (select r.id from runs r where r.act_id = steps.act_id
                                                 and r.trigger = 'legacy' and r.version = 1)
                      where run_id is null and exists (select 1 from runs r where r.act_id = steps.act_id
                                                       and r.trigger = 'legacy' and r.version = 1)"""))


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


def get_act(id_, lang=None, version=None):
    """The act with the steps of one analysis version in one language (default: the latest version).
    A version that did not re-run a step shows the step from the closest earlier version, marked
    inherited_from. Without lang: the latest row of each step across every run (older callers)."""
    with connect() as c:
        a = _one(c, 'select * from acts where id=?', (id_,))
        if not a:
            return None
        for k, empty in JSON_FIELDS.items():
            a[k] = json.loads(a.get(k) or json.dumps(empty()))
        if lang is None:
            a['steps'] = {s['step']: _parsed(s) for s in _all(c, 'select * from steps where act_id=? order by id',
                                                               (id_,))}
        else:
            a['versions'] = _all(c, 'select * from runs where act_id=? and lang=? order by version desc', (id_, lang))
            known = [r['version'] for r in a['versions']]
            v = version if version in known else (known[0] if known else None)
            a['version'] = v
            a['steps'] = _version_steps(c, id_, lang, v) if v else {}
        a['review'] = _one(c, 'select * from reviews where act_id=?', (id_,)) or {'status': 'pending', 'note': ''}
    return a


def _parsed(s):
    s['result'] = json.loads(s['result']) if s['result'] else None
    return s


def _version_steps(c, act_id, lang, v):
    rows = _all(c, """select steps.*, runs.version from steps join runs on steps.run_id = runs.id
                      where runs.act_id=? and runs.lang=? and runs.version<=? order by runs.version, steps.id""",
                (act_id, lang, v))
    steps = {}
    for s in map(_parsed, rows):
        if s['version'] == v:
            steps[s['step']] = s
        elif s['result'] is not None and s['step'] not in OWN_STEPS:   # only successful results are lent
            steps[s['step']] = {**s, 'inherited_from': s['version']}
    return steps


def last_results(act_id, lang):
    """The latest successful result of each step across every version: what a new run builds on, so a
    failed version does not hide a good earlier result."""
    with connect() as c:
        rows = _all(c, """select steps.step, steps.result from steps join runs on steps.run_id = runs.id
                          where runs.act_id=? and runs.lang=? and steps.result is not null
                          order by runs.version, steps.id""", (act_id, lang))
    return {r['step']: json.loads(r['result']) for r in rows}


def start_run(act_id, lang, trigger='admin', owner='platform'):
    """Opens the next version of an analysis. Returns (run id, version)."""
    q = """insert into runs(act_id, lang, version, owner, trigger)
           values(?, ?, (select coalesce(max(version), 0) + 1 from runs where act_id=? and lang=?), ?, ?)"""
    args = (act_id, lang, act_id, lang, owner, trigger)
    with connect(write=True) as c:
        if is_pg():   # read back this insert's row, never another run's (read committed sees concurrent ones)
            r = _row(c.execute(_sql(q + ' returning id, version'), args).fetchone())
        else:
            r = _one(c, 'select id, version from runs where id=?', (c.execute(q, args).lastrowid,))
    return r['id'], r['version']


def finish_run(run_id, status, error=None):
    with connect(write=True) as c:
        c.execute(_sql(f'update runs set status=?, error=?, finished={_now()} where id=?'), (status, error, run_id))


def reset_interrupted():
    """At startup: an analysis still marked as running was cut off by a restart (redeploy, scale to zero, crash).
    Mark it as an error so it can be run again instead of answering 409 forever."""
    with connect(write=True) as c:
        c.execute(_sql("update acts set status='error:interrupted' where status like ?"), ('analyzing%',))
        c.execute(_sql(f"update runs set status='error', error='interrupted', finished={_now()} "
                       "where status='running'"))


def set_status(id_, value):
    with connect(write=True) as c:
        c.execute(_sql('update acts set status=? where id=?'), (value, id_))


def save_step(act_id, step, provider, model, result=None, error=None, tokens_in=0, tokens_out=0, cost=None, *,
              run_id):
    """run_id is required (None only for tests that build an older database): a step outside a run is
    invisible in the versions."""
    with connect(write=True) as c:
        c.execute(_sql("""insert into steps(act_id, step, provider, model, result, error, input_tokens, output_tokens,
                          cost_usd, run_id) values(?,?,?,?,?,?,?,?,?,?)"""),
                  (act_id, step, provider, model,
                   json.dumps(result, ensure_ascii=False) if result is not None else None,
                   error, tokens_in, tokens_out, cost, run_id))


def month_spend():
    """This month's spend: analysis steps plus act embeddings (the explorer)."""
    start = dt.datetime.now(dt.timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    since = (start if is_pg() else start.strftime('%Y-%m-%d %H:%M:%S'),)
    with connect() as c:
        r = _one(c, """select coalesce(sum(cost_usd),0) usd, coalesce(sum(input_tokens),0) tokens_in,
                       coalesce(sum(output_tokens),0) tokens_out from steps
                       where provider not in ('mock','code') and created >= ?""", since)
        e = _one(c, """select coalesce(sum(cost_usd),0) usd, coalesce(sum(tokens),0) tokens_in from embeddings
                       where model <> 'mock' and created >= ?""", since)
    r['usd'], r['tokens_in'] = float(r['usd']) + float(e['usd']), int(r['tokens_in']) + int(e['tokens_in'])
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

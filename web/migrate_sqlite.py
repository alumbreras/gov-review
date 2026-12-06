"""Copy an existing SQLite store (web/data/gov.db) into the PostgreSQL database in DATABASE_URL.

Usage: DATABASE_URL=postgresql://... .venv/bin/python migrate_sqlite.py [path/to/gov.db]
Idempotent: existing rows (same id) are left untouched. Runs and steps keep their ids and timestamps, so a
step still points to its run. Open the app once on the SQLite file first, so it has runs (db.init migrates it).
Refuses to copy into a database that already has runs: their ids could collide with the copied ones."""
import sqlite3
import sys
from pathlib import Path

import db
import llm  # noqa: F401  (loads web/.env at import, so DATABASE_URL can live there; db reads it at call time)


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else db.PATH
    if not db.is_pg():
        sys.exit('DATABASE_URL must point to PostgreSQL')
    if not src.exists():
        sys.exit(f'{src} not found')
    db.init()
    s = sqlite3.connect(src)
    s.row_factory = sqlite3.Row
    if 'run_id' not in {r['name'] for r in s.execute('pragma table_info(steps)')}:
        sys.exit(f'{src} has no analysis versions yet: start the app once on it (without DATABASE_URL)')
    with db.connect() as c:
        if c.execute('select count(*) n from runs').fetchone()['n']:
            sys.exit('The PostgreSQL database already has runs: copying could mix run ids')
    tables = {
        'acts': db.FIELDS + ['status', 'created'],
        'runs': ['id', 'act_id', 'lang', 'version', 'owner', 'trigger', 'status', 'error', 'created', 'finished'],
        'steps': ['id', 'act_id', 'step', 'provider', 'model', 'result', 'error', 'input_tokens', 'output_tokens',
                  'cost_usd', 'created', 'run_id'],
        'reviews': ['act_id', 'status', 'note', 'updated'],
    }
    keys = {'acts': 'id', 'runs': 'id', 'steps': 'id', 'reviews': 'act_id'}
    with db.connect(write=True) as c:
        for table, cols in tables.items():
            rows = [tuple(r[k] for k in cols) for r in s.execute(f'select {",".join(cols)} from {table}')]
            before = c.execute(f'select count(*) n from {table}').fetchone()['n']
            # SQLite stores UTC 'YYYY-MM-DD HH:MM:SS' without zone: mark it as UTC
            vals = ','.join("(%s::text || '+00')::timestamptz" if k in ('created', 'updated', 'finished') else '%s'
                            for k in cols)
            with c.cursor() as cur:
                cur.executemany(f'insert into {table}({",".join(cols)}) values({vals}) '
                                f'on conflict({keys[table]}) do nothing', rows)
            after = c.execute(f'select count(*) n from {table}').fetchone()['n']
            print(f'{table}: {len(rows)} in SQLite, {after - before} inserted, {after} in PostgreSQL')
        for table in ('runs', 'steps'):
            c.execute(f"select setval(pg_get_serial_sequence('{table}','id'), "
                      f"coalesce((select max(id) from {table}), 1))")
    db.close()


if __name__ == '__main__':
    main()

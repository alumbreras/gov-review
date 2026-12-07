"""gov-review · legal acts monitor. Local web app (single user). Run:
    web/.venv/bin/uvicorn app:app --app-dir web --host 127.0.0.1 --port 8800
"""
import datetime as dt
import threading
import time
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import db
import decree_laws
import explore
import llm
import pipeline
import sources

HERE = Path(__file__).parent
VIEWER = HERE.parent / 'laws' / 'viewer'   # hand-written pilot briefs; not part of the public repo
app = FastAPI(title='gov-review · legal acts')
app.add_middleware(GZipMiddleware, minimum_size=2000)     # the explorer map is a large JSON
db.init(legacy_lang=pipeline.OUTPUT_LANG)
db.reset_interrupted()   # single instance: nothing can be running at startup

SYNC = dict(running=False, done=0, total=0, new=0, error=None, last=None)
REVIEW_STATUSES = ('pending', 'approved', 'returned', 'discarded')


def _sync(days, source_ids=None):
    """Reads the enabled sources in sources.yaml. Metadata only: no text, no LLM."""
    until = dt.date.today()
    since = until - dt.timedelta(days=days - 1)
    selected = {k: s for k, s in sources.all_sources().items() if not source_ids or k in source_ids}
    SYNC.update(running=True, done=0, total=len(selected), new=0, error=None, current=None, by_source={})
    try:
        for k, s in selected.items():
            SYNC['current'] = s.conf['name']
            n = 0
            try:
                for act in s.list_acts(since, until):
                    if not db.exists(act['id']):
                        n += 1
                    db.save_act(act)
                    if k == 'boe':
                        time.sleep(0.2)        # the BOE needs one XML request per act: go easy
            except Exception as e:             # one failing source does not stop the others
                SYNC['error'] = f"{s.conf['name']}: {type(e).__name__}: {e}"
            SYNC['by_source'][k] = n
            SYNC['new'] += n
            SYNC['done'] += 1
        SYNC['last'] = dt.datetime.now().isoformat(timespec='seconds')
    finally:
        SYNC.update(running=False, current=None)


class SyncRequest(BaseModel):
    days: int = 14
    sources: list = []


class AnalyzeRequest(BaseModel):
    steps: list = list(pipeline.STEPS)


class ReviewRequest(BaseModel):
    status: str
    note: str = ''


def _act_or_404(id_, version=None):
    a = db.get_act(id_, pipeline.OUTPUT_LANG, version)
    if not a or (version is not None and a['version'] != version):
        raise HTTPException(404)
    return decree_laws.annotate([a])[0]


@app.get('/api/status')
def status():
    return dict(main=llm.public('main'), audit=llm.public('audit'), month_spend=db.month_spend(),
                monthly_limit_usd=llm.env_float('MONTHLY_LIMIT_USD'), sync=SYNC, has_viewer=VIEWER.is_dir(),
                database=db.backend(), output_lang=pipeline.OUTPUT_LANG)


@app.post('/api/sync')
def sync(r: SyncRequest):
    if SYNC['running']:
        return SYNC
    threading.Thread(target=_sync, args=(max(1, min(r.days, 120)), r.sources), daemon=True).start()
    return {**SYNC, 'running': True}


@app.get('/api/sources')
def list_sources():
    return {**sources.public(), 'issuers': db.issuers('local')}


@app.get('/api/acts')
def list_acts(priority: str = 'high,medium', source: str = '', level: str = '', jurisdiction: str = '',
              issuer: str = '', q: str = ''):
    pr = [p for p in priority.split(',') if p] if priority != 'all' else None
    return decree_laws.annotate(db.list_acts(pr, source or None, level or None, jurisdiction or None, issuer or None,
                                             q.strip() or None))


@app.get('/api/acts/{id_}')
def get_act(id_: str, version: int = None):
    return _act_or_404(id_, version)


@app.get('/api/acts/{id_}/text', response_class=PlainTextResponse)
def act_text(id_: str):
    return pipeline.full_text(_act_or_404(id_))


@app.get('/api/acts/{id_}/estimate')
def estimate(id_: str, steps: str = ','.join(pipeline.STEPS)):
    _act_or_404(id_)
    return pipeline.estimate(id_, [s for s in steps.split(',') if s in pipeline.STEPS])


@app.post('/api/acts/{id_}/analyze')
def analyze(id_: str, r: AnalyzeRequest, bg: BackgroundTasks):
    a = _act_or_404(id_)
    if a['status'].startswith('analyzing'):
        raise HTTPException(409, 'Already being analyzed')
    steps = [s for s in r.steps if s in pipeline.STEPS]
    for s in steps:
        c = llm.config(pipeline.ROLE[s])
        if not c['ready']:
            raise HTTPException(400, c.get('reason') or 'Provider not configured')
    est = pipeline.estimate(id_, steps)
    if not est['within_limit']:
        raise HTTPException(402, 'Would exceed the monthly spending limit (MONTHLY_LIMIT_USD), '
                                 'or no prices are set to check it')
    db.set_status(id_, 'analyzing')
    bg.add_task(pipeline.run, id_, steps)
    return {'ok': True, 'estimate': est}


@app.post('/api/acts/{id_}/review')
def review(id_: str, r: ReviewRequest):
    _act_or_404(id_)
    if r.status not in REVIEW_STATUSES:
        raise HTTPException(400, 'Invalid review status')
    db.save_review(id_, r.status, r.note)
    return _act_or_404(id_)['review']


@app.get('/api/explore')
def explore_map():
    pts, total = explore.points()
    return dict(points=pts, total_acts=total, model=explore.model_id(), build=explore.STATE)


@app.get('/api/explore/status')
def explore_status():
    """Light polling while a build runs: the full map is fetched once, at the end."""
    return explore.STATE


@app.post('/api/explore/build')
def explore_build():
    """Embeds acts not embedded yet and redraws the map, in the background."""
    err = explore.start_build()
    if err:
        raise HTTPException(409 if err == 'already running' else 402, err)
    return explore.STATE


@app.get('/api/explore/search')
def explore_search(q: str, k: int = 12):
    try:
        found = explore.search(q, k)
    except OverflowError as e:
        raise HTTPException(429, str(e)) from e
    except PermissionError as e:
        raise HTTPException(402, str(e)) from e
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e
    if found is None:
        raise HTTPException(400, 'Empty search')
    return found


if VIEWER.is_dir():
    app.mount('/viewer', StaticFiles(directory=VIEWER, html=True), name='viewer')
app.mount('/static', StaticFiles(directory=HERE / 'static'), name='static')


@app.get('/')
def home():
    return FileResponse(HERE / 'static' / 'index.html')

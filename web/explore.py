"""Act explorer: one embedding per act, a 2D map of all acts (t-SNE) and search by meaning.

The title is embedded, plus the official subject terms where the source gives them (BOE «materias»): national
titles often name only the law they amend («se modifica el Estatuto de los Trabajadores»), not the topic. Analysis
summaries are left out: few acts have one, and they would place acts by whether they were analysed.
t-SNE keeps neighbours together but distances between far clusters mean little; the map is for browsing, the
similarity scores come from the vectors themselves.
"""
import base64
import hashlib
import json
import threading
import time
from collections import deque

import numpy as np

import db
import formulas
import llm

BATCH = 256                 # texts per embeddings call
MAX_QUERY = 200             # characters of a search
SEARCHES_PER_MINUTE = 30    # whole instance: each search is an API call
MIN_POINTS = 5              # t-SNE needs a few points
# Lives on the server, so a page opened mid-build shows the same progress (`total`: acts to embed in this build;
# `phase`: 'embedding', then 'layout' while the map is drawn).
STATE = {'running': False, 'error': None, 'embedded': 0, 'total': 0, 'phase': None, 'cost_usd': 0.0, 'finished': None}
_cache = {'key': None, 'data': ([], None)}
_searches = deque()
_lock = threading.Lock()            # rate limiter
_build_lock = threading.Lock()      # one build at a time (a double click must not pay twice)
_cache_lock = threading.Lock()
SEARCH_ROW = '_search:'             # act_id prefix of the daily row that counts search spend (no vector)


def model_id():
    cfg = llm.embed_config()
    return 'mock' if cfg['provider'] == 'mock' else f"{cfg['model']}@{llm.EMBED_DIM}"


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _pack(v):
    return base64.b64encode(np.asarray(v, dtype='<f4').tobytes()).decode()


def _unpack(s):
    return np.frombuffer(base64.b64decode(s), dtype='<f4')


def text_of(a):
    """What represents an act: its title without legal boilerplate (formulas.yaml), and its official subject terms if
    any. The boilerplate («Real Decreto N/2026, de…», «Aprovació inicial de l'expedient…») grouped acts by genre,
    not topic (experiment of 2026-12-07, issue #27)."""
    title, subjects = formulas.strip((a.get('title') or '').strip(), a), a.get('subjects')
    if isinstance(subjects, str):
        subjects = json.loads(subjects or '[]')
    terms = [s for s in subjects or [] if isinstance(s, str) and s.strip()]
    return f"{title}. {', '.join(terms)}" if title and terms else title


def pending(model):
    """(act id, text) of acts with no embedding for this model, or whose text changed since."""
    with db.connect() as c:
        acts = db._all(c, f"select id, title, subjects, {', '.join(formulas.FIELDS)} from acts")
        have = {r['act_id']: r['text_hash'] for r in db._all(c, 'select act_id, text_hash from embeddings '
                                                                 'where model=?', (model,))}
    todo = [(a['id'], text_of(a)) for a in acts]
    return [(i, t) for i, t in todo if t and have.get(i) != _hash(t)]


def _save(model, rows):
    """Replaces each act's vector. Tokens and cost add up over re-embeddings, so the month's spend never drops."""
    with db.connect(write=True) as c:
        for act_id, h, vec, tokens, cost in rows:
            old = db._one(c, 'select tokens, cost_usd from embeddings where act_id=? and model=?', (act_id, model))
            if old:
                tokens = (tokens or 0) + (old['tokens'] or 0)
                cost = None if cost is None or old['cost_usd'] is None else cost + old['cost_usd']
            c.execute(db._sql('delete from embeddings where act_id=? and model=?'), (act_id, model))
            c.execute(db._sql('insert into embeddings(act_id, model, text_hash, vector, tokens, cost_usd) '
                              'values(?,?,?,?,?,?)'), (act_id, model, h, vec, tokens, cost))


def embed_missing(limit=None):
    """Embeds what is pending, in batches. Each act row carries its share of the batch's tokens and cost, so the
    monthly spend counts it. Returns (acts embedded, USD spent; None if a cost was unknown)."""
    model, todo = model_id(), pending(model_id())
    todo = todo[:limit] if limit else todo
    done, spent = 0, 0.0
    for i in range(0, len(todo), BATCH):
        chunk = todo[i:i + BATCH]
        vectors, usage = llm.embed([t for _, t in chunk])
        share = None if usage['cost'] is None else usage['cost'] / len(chunk)
        tokens = usage['tokens_in'] // len(chunk)
        _save(model, [(a, _hash(t), _pack(v), tokens, share) for (a, t), v in zip(chunk, vectors)])
        done += len(chunk)
        spent = None if spent is None or usage['cost'] is None else spent + usage['cost']
        STATE.update(embedded=done, cost_usd=spent)
    return done, spent


def _vectors(model):
    with db.connect() as c:
        rows = db._all(c, 'select act_id, vector from embeddings where model=? and vector is not null '
                          'order by act_id', (model,))
    return [r['act_id'] for r in rows], (np.stack([_unpack(r['vector']) for r in rows]) if rows else None)


def project(x):
    """2D coordinates in [0, 1] (aspect kept). Fixed seeds: the same vectors give the same map."""
    from sklearn.decomposition import PCA
    from sklearn.manifold import TSNE
    n = len(x)
    z = PCA(min(50, n - 1, x.shape[1]), svd_solver='full', random_state=0).fit_transform(x)
    y = TSNE(2, init='pca', random_state=0, perplexity=min(30.0, (n - 1) / 3)).fit_transform(z)
    y = y - y.min(axis=0)
    return y / (y.max() or 1.0)


def build_layout():
    """Recomputes the whole map from the stored vectors of the current model."""
    model = model_id()
    ids, x = _vectors(model)
    coords = project(x) if len(ids) >= MIN_POINTS else []
    with db.connect(write=True) as c:
        c.execute('delete from layout')
        # A cursor: psycopg connections have no executemany (only SQLite's do); broke the map on Cloud Run.
        c.cursor().executemany(db._sql('insert into layout(act_id, model, x, y) values(?,?,?,?)'),
                               [(a, model, float(px), float(py)) for a, (px, py) in zip(ids, coords)])
    _cache['key'] = None
    return len(coords)


def estimate():
    """(acts pending, estimated USD or None) for a build, checked against the monthly limit before starting."""
    todo = pending(model_id())
    cfg = llm.embed_config()
    tokens = sum(len(t) for _, t in todo) / 3      # Spanish and Catalan titles: about 3 characters per token
    return len(todo), (0.0 if cfg['provider'] == 'mock' else
                       None if cfg.get('price') is None else tokens / 1e6 * cfg['price'])


def _over_limit(usd):
    """An error message if spending `usd` (None: unknown) would break the monthly limit, else None."""
    limit = llm.env_float('MONTHLY_LIMIT_USD')
    if limit is None:
        return None
    if usd is None:
        return 'set PRICE_EMBED_USD_MTOK to check the monthly limit'
    return 'over the monthly limit' if db.month_spend()['usd'] + usd > limit else None


def start_build():
    """Starts embedding + layout in the background. Returns an error message, or None if it started."""
    with _build_lock:
        if STATE['running']:
            return 'already running'
        if not llm.embed_config()['ready']:
            return llm.embed_config()['reason']
        n, usd = estimate()
        err = _over_limit(usd) if n else None
        if err:
            return err
        STATE.update(running=True, error=None, embedded=0, total=n, phase='embedding', cost_usd=0.0)
    threading.Thread(target=_build, daemon=True).start()
    return None


def _build():
    try:
        embed_missing()
        STATE['phase'] = 'layout'
        build_layout()
    except Exception as e:  # shown on the explorer page
        STATE['error'] = f'{type(e).__name__}: {e}'
    finally:
        STATE.update(running=False, phase=None, finished=time.strftime('%Y-%m-%d %H:%M:%S'))


def points():
    """Every act on the map, with what the page colours and filters by."""
    with db.connect() as c:
        rows = db._all(c, """select l.act_id id, l.x, l.y, substr(a.title, 1, 240) title, a.jurisdiction, a.act_type,
                             a.priority, a.pub_date, a.status from layout l join acts a on a.id = l.act_id
                             where l.model = ?""", (model_id(),))
        total = db._one(c, 'select count(*) n from acts')['n']
    for r in rows:
        r['x'], r['y'] = round(r['x'], 4), round(r['y'], 4)
    return rows, int(total)


def _matrix(model):
    """Normalised vectors of the acts on the map, cached until the map changes (count and coordinates)."""
    with db.connect() as c:
        k = db._one(c, 'select count(*) n, sum(x) sx from layout where model=?', (model,))
    key = (model, int(k['n']), round(float(k['sx'] or 0), 6))
    with _cache_lock:
        if _cache['key'] != key:
            ids, x = _vectors(model)
            with db.connect() as c:
                on_map = {r['act_id'] for r in db._all(c, 'select act_id from layout where model=?', (model,))}
            keep = [i for i, a in enumerate(ids) if a in on_map]
            m = x[keep] if keep else np.zeros((0, llm.EMBED_DIM), dtype='<f4')
            m = m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
            _cache.update(key=key, data=([ids[i] for i in keep], m))
        return _cache['data']


def _allowed():
    """Instance-wide rate limit: each search embeds the query with a paid API."""
    with _lock:
        now = time.monotonic()
        while _searches and now - _searches[0] > 60:
            _searches.popleft()
        if len(_searches) >= SEARCHES_PER_MINUTE:
            return False
        _searches.append(now)
        return True


def search(q, k=12):
    """Nearest acts to a free-text query. t-SNE cannot place a new point, so the query goes next to its closest
    act (an approximation, labelled as such on the page)."""
    q = (q or '').strip()[:MAX_QUERY]
    if not q:
        return None
    if not _allowed():
        raise OverflowError('too many searches, try again in a minute')
    ids, m = _matrix(model_id())
    if not ids:
        return {'query': q, 'neighbours': [], 'position': None}
    cfg = llm.embed_config()
    err = _over_limit(0.0 if cfg['provider'] == 'mock' else None if cfg.get('price') is None
                      else len(q) / 3 / 1e6 * cfg['price'])
    if err:
        raise PermissionError(err)
    vectors, usage = llm.embed([q])
    _count_search(usage)
    vec = np.asarray(vectors[0], dtype='<f4')
    sims = m @ (vec / max(float(np.linalg.norm(vec)), 1e-9))
    top = np.argsort(-sims)[:max(1, min(k, 50))]
    neighbours = [{'id': ids[i], 'similarity': round(float(sims[i]), 4)} for i in top]
    return {'query': q, 'neighbours': neighbours, 'position': _place([n['id'] for n in neighbours],
                                                                       [float(sims[i]) for i in top])}


def _count_search(usage):
    """Adds a search's tokens and cost to today's search row, so the monthly spend includes searches."""
    if usage.get('provider') == 'mock':
        return
    _save(model_id(), [(SEARCH_ROW + time.strftime('%Y-%m-%d'), None, None, usage.get('tokens_in') or 0,
                        usage.get('cost'))])


PLACE_RADIUS = 0.05     # map units: neighbours this close to the closest act share in placing the query


def _place(ids, sims):
    """Next to the closest act, pulled towards the other neighbours of its own group. A plain mean over all
    neighbours fell in empty space when they sat in different groups (real data, 2026-12-06)."""
    with db.connect() as c:
        xy = {r['act_id']: (r['x'], r['y']) for r in db._all(
            c, f"select act_id, x, y from layout where act_id in ({','.join('?' * len(ids))})", tuple(ids))}
    found = [(a, s) for a, s in zip(ids, sims) if a in xy]
    if not found:
        return None
    first = np.array(xy[found[0][0]])
    near = [(xy[a], s) for a, s in found if np.linalg.norm(np.array(xy[a]) - first) <= PLACE_RADIUS]
    w = np.array([max(s, 0.0) ** 4 for _, s in near]) + 1e-9
    pts = np.array([p for p, _ in near])
    x, y = (pts * w[:, None]).sum(axis=0) / w.sum()
    return {'x': round(float(x), 4), 'y': round(float(y), 4)}

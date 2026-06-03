"""
Quick live test for Bug 1 (graph.search returns 0) and Bug 2 (interview timeout).
Run from project root with: backend\.venv\Scripts\python.exe test_bugs.py
"""
import sys, os, json, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

ZEP_API_KEY = os.environ.get('ZEP_API_KEY', 'openzep-mirofish')
ZEP_API_URL = os.environ.get('ZEP_API_URL', 'http://localhost:8000')
GRAPH_ID    = 'mirofish_9ecd762c26184647'
SIM_ID      = 'sim_fbeb6bf9e233'
SIM_DIR     = os.path.join(os.path.dirname(__file__),
              'backend', 'uploads', 'simulations', SIM_ID)

from zep_cloud.client import Zep
client = Zep(api_key=ZEP_API_KEY, base_url=ZEP_API_URL)

# ── BUG 1A: Does graph.search() throw or silently return 0? ──────────────────
print('\n=== BUG 1A: graph.search() with reranker ===')
try:
    r = client.graph.search(
        graph_id=GRAPH_ID, query='Physical AI HBM Nvidia', limit=5,
        scope='edges', reranker='cross_encoder'
    )
    edges = r.edges if getattr(r, 'edges', None) else []
    print(f'  RETURNED (no exception): edges={len(edges)}')
    if edges:
        print(f'  first edge fact: {getattr(edges[0], "fact", "")[:100]}')
except Exception as e:
    print(f'  EXCEPTION {type(e).__name__}: {str(e)[:120]}')

# ── BUG 1B: Does graph.search() WITHOUT reranker work? ───────────────────────
print('\n=== BUG 1B: graph.search() without reranker ===')
try:
    r = client.graph.search(
        graph_id=GRAPH_ID, query='Physical AI HBM Nvidia', limit=5, scope='edges'
    )
    edges = r.edges if getattr(r, 'edges', None) else []
    print(f'  RETURNED: edges={len(edges)}')
except Exception as e:
    print(f'  EXCEPTION {type(e).__name__}: {str(e)[:120]}')

# ── BUG 1C: Does get_by_graph_id work and do edges have .fact? ───────────────
print('\n=== BUG 1C: graph.edge.get_by_graph_id (raw listing) ===')
try:
    edges = client.graph.edge.get_by_graph_id(GRAPH_ID, limit=5)
    print(f'  RETURNED: {len(edges)} edges')
    for i, e in enumerate(edges[:3]):
        fact = getattr(e, 'fact', '') or ''
        name = getattr(e, 'name', '') or ''
        print(f'  [{i}] name={name[:50]!r}  fact={fact[:80]!r}')
except Exception as e:
    print(f'  EXCEPTION {type(e).__name__}: {str(e)[:120]}')

# ── BUG 1D: Simulate _local_search keyword matching ──────────────────────────
print('\n=== BUG 1D: _local_search keyword match simulation ===')
try:
    edges = client.graph.edge.get_by_graph_id(GRAPH_ID, limit=200)
    query = 'Physical AI HBM Nvidia Intel'
    keywords = [w.lower() for w in query.split() if len(w) > 2]
    hits = []
    for e in edges:
        fact = (getattr(e, 'fact', '') or '').lower()
        name = (getattr(e, 'name', '') or '').lower()
        score = sum(1 for k in keywords if k in fact or k in name)
        if score > 0:
            hits.append((score, getattr(e, 'fact', '') or getattr(e, 'name', '')))
    hits.sort(reverse=True)
    print(f'  Edges fetched: {len(edges)}, keyword hits: {len(hits)}')
    for score, text in hits[:3]:
        print(f'  [score={score}] {text[:100]}')
except Exception as e:
    print(f'  EXCEPTION {type(e).__name__}: {str(e)[:120]}')

# ── BUG 2A: Is the simulation subprocess alive? ───────────────────────────────
print('\n=== BUG 2A: subprocess alive check (env_status.json) ===')
status_file = os.path.join(SIM_DIR, 'env_status.json')
if os.path.exists(status_file):
    with open(status_file) as f:
        s = json.load(f)
    print(f'  status={s.get("status")}  timestamp={s.get("timestamp")}')
else:
    print('  FILE NOT FOUND')

# ── BUG 2B: Send a real IPC command and time the response ────────────────────
print('\n=== BUG 2B: send IPC batch_interview and time response ===')
import uuid
from datetime import datetime

cmd_id = str(uuid.uuid4())
cmd_dir = os.path.join(SIM_DIR, 'ipc_commands')
rsp_dir = os.path.join(SIM_DIR, 'ipc_responses')
cmd_file = os.path.join(cmd_dir, f'{cmd_id}.json')
rsp_file = os.path.join(rsp_dir, f'{cmd_id}.json')

command = {
    'command_id': cmd_id,
    'command_type': 'batch_interview',
    'args': {
        'interviews': [
            {'agent_id': 0, 'prompt': 'In one sentence, what is your view on Physical AI?'}
        ]
    },
    'timestamp': datetime.now().isoformat()
}

os.makedirs(cmd_dir, exist_ok=True)
os.makedirs(rsp_dir, exist_ok=True)

with open(cmd_file, 'w') as f:
    json.dump(command, f)

print(f'  Command written: {cmd_id}')
print(f'  Waiting up to 30s for response (just checking if subprocess picks it up)...')

start = time.time()
found = False
for _ in range(60):   # poll for 30s max
    time.sleep(0.5)
    if os.path.exists(rsp_file):
        found = True
        elapsed = time.time() - start
        with open(rsp_file) as f:
            rsp = json.load(f)
        print(f'  RESPONSE ARRIVED in {elapsed:.1f}s: status={rsp.get("status")}')
        # cleanup
        try: os.remove(cmd_file)
        except: pass
        try: os.remove(rsp_file)
        except: pass
        break
    if not os.path.exists(cmd_file):
        print(f'  Command file was picked up at {time.time()-start:.1f}s (processing...)')

if not found:
    elapsed = time.time() - start
    cmd_exists = os.path.exists(cmd_file)
    print(f'  No response after {elapsed:.1f}s — cmd_file_still_exists={cmd_exists}')
    if cmd_exists:
        print('  => Subprocess did NOT pick up the command (likely dead)')
    else:
        print('  => Command was picked up but response not yet written (still processing)')
    try: os.remove(cmd_file)
    except: pass

print('\nDone.')

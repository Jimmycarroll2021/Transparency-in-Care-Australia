"""Polite live reads (project fetch: robots.txt checked on every hop, 1.5 s spacing). Saves to scratch only."""
import sys, json, hashlib; sys.path.insert(0, '/mnt/ai/Transparency-in-Care-Australia')
from scrapers import common
OUT = '/tmp/claude-1000/s/807435575353/scratchpad/audit/live/'
urls = json.load(open(sys.argv[1]))
log = {}
for name, u in urls.items():
    try:
        f = common.fetch(u, retries=0)
        open(OUT + name, 'wb').write(f.content)
        log[name] = {'url': u, 'final_url': f.final_url, 'status': f.status, 'bytes': len(f.content), 'fetched_at': f.fetched_at, 'sha256': hashlib.sha256(f.content).hexdigest(), 'last_modified': f.last_modified}
    except Exception as e:
        log[name] = {'url': u, 'error': type(e).__name__ + ': ' + str(e)[:200]}
    print(name, {k: v for k, v in log[name].items() if k in ('status', 'bytes', 'error', 'final_url')})
old = {}
try: old = json.load(open(OUT + 'log.json'))
except Exception: pass
old.update(log); json.dump(old, open(OUT + 'log.json', 'w'), indent=1)

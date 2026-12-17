"""SA: own section reading of the saved ESB pages against every SA action on the site."""
import re, glob, json, gzip, csv, io, os, collections, sys, difflib
from bs4 import BeautifulSoup
from lib import *
pages = {}
for f in glob.glob(R + 'data/raw/sa-enforcement/2026-12-10T2244Z-*.html'):
    url = json.load(open(f + '.meta.json'))['url']
    s = BeautifulSoup(open(f, encoding='utf-8', errors='replace').read(), 'lxml')
    m = s.find('main') or s.body; secs = []
    for h in m.find_all('h2'):
        parts = []
        for sib in h.find_all_next():
            if sib.name == 'h2': break
            if sib.name in ('p', 'li', 'h3', 'h4') : parts.append(re.sub(r'\s+', ' ', sib.get_text(' ', strip=True).replace('\xa0', ' ')))
        secs.append({'head': re.sub(r'\s+', ' ', h.get_text(' ', strip=True).replace('\xa0', ' ')), 'text': ' \n'.join(parts)})
    pages[url] = secs
print({u.split('/')[-1]: len(v) for u, v in pages.items()})
D2 = re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b')
def dates(t): return set(long_dates(t)) | {'%s-%02d-%02d' % (y, int(m), int(d)) for d, m, y in D2.findall(t)}
def action_text(t):
    m = re.search(r'(Action Taken:?|Type of action:?)(.*)', t, re.S | re.I); return m.group(2) if m else t
KW = {'compliance_notice': r'compliance notice', 'emergency_action_notice': r'emergency action', 'condition_imposed': r'condition', 'approval_cancelled': 'cancel', 'approval_suspended': 'suspen', 'enforceable_undertaking': 'undertaking', 'prohibition_notice': 'prohibit'}
p = R + 'data/raw/acecqa-services/'; reg = {}
for gz in sorted(x for x in os.listdir(p) if x.endswith('.gz'))[-1:]:
    for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig')): reg[r['ServiceApprovalNumber']] = r
norm = lambda x: re.sub(r'[^a-z0-9]+', ' ', x.lower().replace('’', "'")).strip()
c = collections.Counter(); bad = []; used = collections.Counter()
for se, d, t, _, flag, url in site_actions('SA'):
    secs = pages.get(url, [])
    g = reg.get(se)
    if flag: cand = [i for i, s in enumerate(secs) if re.search(r'SE[\s\-–]*' + se[3:], s['head'] + ' ' + s['text'][:400])]
    else: cand = [i for i, s in enumerate(secs) if g and (norm(g['ServiceName']) in norm(s['head']) or norm(s['head']) in norm(g['ServiceName']) or difflib.SequenceMatcher(None, norm(g['ServiceName']), norm(s['head'])).ratio() > .85)]
    def good(i):
        at = action_text(secs[i]['text']); ds = dates(at) or dates(secs[i]['text'])
        d_ok = (d in ds) if d else not dates(at.split('\n')[0])
        t_ok = bool(re.search(KW.get(t, 'ZZZ'), at.split('requiring')[0][:400], re.I))
        return d_ok, t_ok
    res = sorted(((good(i), -used[(url, i, d, t)], i) for i in cand), reverse=True)
    if not cand: c['section not found'] += 1; bad.append((se, d, t, flag, url.split('/')[-1], 'NO SECTION')); continue
    (d_ok, t_ok), _, i = res[0]; used[(url, i, d, t)] += 1
    k = ('ok' if d_ok and t_ok else 'date differs' if t_ok else 'type differs' if d_ok else 'date and type differ') + (' (by number)' if flag else ' (name only)')
    c[k] += 1
    if not (d_ok and t_ok): bad.append((se, d, t, flag, url.split('/')[-1], k, len(cand), action_text(secs[i]['text'])[:160].replace('\n', ' ')))
    if not flag and '--show' in sys.argv: print('  name-only', se, g['ServiceName'] if g else None, '||', secs[i]['head'], '||', g['Suburb'] if g else None, g['Suburb'].lower() in secs[i]['text'].lower() if g else None)
for k, v in sorted(c.items()): print(v, k)
for b in bad: print(b)
dup = [k for k, v in used.items() if v > 1]; print('site rows sharing one printed section/date/type:', sum(used[k] - 1 for k in dup))

"""QLD (all name-only): each site action against the saved register table row with the same linked document and date,
and the printed service name against the National Registers name for that SE number."""
import re, gzip, csv, io, os, json, collections
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from lib import *
f = R + 'data/raw/qld-enforcement/2026-12-10T2244Z.html'
base = json.load(open(f + '.meta.json'))['final_url']
s = BeautifulSoup(open(f, encoding='utf-8', errors='replace').read(), 'lxml')
rows = []
for t in (s.find('main') or s.body).find_all('table'):
    yr = t.find_previous(['h2', 'h3']).get_text(strip=True)
    for tr in t.find_all('tr')[1:]:
        c = tr.find_all(['td', 'th'])
        if len(c) < 3: continue
        cell = [re.sub(r'\s+', ' ', x.get_text(' ', strip=True).replace('​', '')).strip() for x in c]
        parts = [re.sub(r'\s+', ' ', x.replace('​', '')).strip() for x in c[0].get_text('\n').split('\n') if x.replace('​', '').strip()]
        m = re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})', cell[1])
        rows.append({'year': yr, 'names': parts, 'date': '%s-%02d-%02d' % (m.group(3), int(m.group(2)), int(m.group(1))) if m else None,
                     'details': cell[2], 'links': [urljoin(base, a['href']) for a in tr.find_all('a', href=True)]})
print('register rows', len(rows), collections.Counter(r['year'] for r in rows))
p = R + 'data/raw/acecqa-services/'; g = sorted(x for x in os.listdir(p) if x.endswith('.gz'))[-1]
reg = {r['ServiceApprovalNumber']: r for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + g), encoding='utf-8-sig'))}
norm = lambda x: re.sub(r'[^a-z0-9]+', ' ', x.lower()).strip()
for se, d, t, _, flag, url in site_actions('QLD'):
    hit = [r for r in rows if r['date'] == d and url in r['links']]
    nm = reg.get(se, {}).get('ServiceName', '')
    res = []
    for r in hit:
        name_ok = any(norm(nm) == norm(n) for n in r['names']) or norm(nm) in norm(' '.join(r['names']))
        res.append((name_ok, r['details'][:70], len(r['names'])))
    print(se, d, t, flag, 'state', reg.get(se, {}).get('State'), '| rows', res)

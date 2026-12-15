"""WA: own read of the saved ECRU table against every WA action on the site."""
import re, json, collections, gzip, csv, io, os
from bs4 import BeautifulSoup
from lib import *
f = R + 'data/raw/wa-enforcement/2026-12-10T0322Z.html'
s = BeautifulSoup(open(f, encoding='utf-8', errors='replace').read(), 'lxml')
rows = []
for tr in s.find_all('tr'):
    c = [re.sub(r'\s+', ' ', x.get_text(' ', strip=True)) for x in tr.find_all('td')]
    if len(c) < 5: continue
    g = lambda lab: next((x.split(':', 1)[1].strip() for x in c if x.lower().startswith(lab)), '')
    m = re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})', g('date of action'))
    rows.append({'date': '%s-%02d-%02d' % (m.group(3), int(m.group(2)), int(m.group(1))) if m else None,
                 'ses': ['SE-' + x for x in re.findall(r'SE[\s\-–]*?(\d{8})', g('service name'))],
                 'prs': ['PR-' + x for x in re.findall(r'PR[\s\-–]*?(\d{8})', g('provider'))],
                 'service': g('service name'), 'type': g('compliance action type'), 'year': g('year of action')})
print('rows', len(rows), 'no date', sum(1 for r in rows if not r['date']), 'years', min(r['year'] for r in rows), max(r['year'] for r in rows))
tc = collections.Counter(r['type'] for r in rows)
site = site_actions('WA'); pairs = collections.Counter(); bad = []; ok = 0
used = collections.Counter()
p = R + 'data/raw/acecqa-services/'; gz = sorted(x for x in os.listdir(p) if x.endswith('.gz'))[-1]
reg = {r['ServiceApprovalNumber']: r for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig'))}
for se, d, t, _, flag, url in site:
    if flag:
        hit = [i for i, r in enumerate(rows) if se in r['ses'] and r['date'] == d]
    else:
        nm = reg.get(se, {}).get('ServiceName', '').lower()
        hit = [i for i, r in enumerate(rows) if r['date'] == d and nm and nm in r['service'].lower()]
        print('name-only', se, d, t, 'rows:', [(rows[i]['type'], rows[i]['ses'], rows[i]['prs']) for i in hit], 'prov in reg', reg.get(se, {}).get('Provider Approval Number'))
    if not hit: bad.append((se, d, t, flag, [(r['date'], r['type']) for r in rows if se in r['ses']][:6])); continue
    ok += 1
    cand = sorted(hit, key=lambda i: used[(i, se)])[0]; used[(cand, se)] += 1
    # pick among same-day rows the one whose printed type gives the site type if any
    pairs[(t, tuple(sorted({rows[i]['type'] for i in hit})))] += 1
print('site WA', len(site), 'key+date found', ok, 'not found', len(bad))
for b in bad: print('  NOT FOUND', b)
for k, v in sorted(pairs.items()): print(v, k)
json.dump(rows, open('wa_raw.json', 'w'))

"""Provider-level actions on the site ('name the provider without naming a service'): WA and VIC rows re-read from the saved copies.
Does the printed row name a service?"""
import json, re, collections, glob
from lib import *
p = json.load(open(R + 'site/public/data/providers.json'))
wa = json.load(open('wa_raw.json')); c = collections.Counter()
for pr, v in p.items():
    for d, t, reg, flag, url in v['pa']:
        if reg == 'WA':
            hit = [r for r in wa if r['date'] == d and (pr in r['prs'] or pr[3:] in re.sub(r'\D', ' ', r.get('service', '')))]
            if not hit: hit = [r for r in wa if r['date'] == d and pr[3:].lstrip('0') in json.dumps(r)]
            if not hit: c[('WA', 'row not found by provider number and date')] += 1; continue
            r = hit[0]; svc = r['service'].strip()
            c[('WA', 'row prints a service number' if re.search(r'(SE|CS)[\s:\-–]*\d{4,}', svc) else 'row prints a service name only' if len(svc) > 3 else 'row prints no service')] += 1
        if reg == 'VIC':
            T = '\n'.join(text_of(glob.glob(R + 'data/raw/vecra-enforcement/2026-12-09T1809Z-' + url.split('enforcement-actions-')[1] + '.html')[0]))
            ctxs = [T[max(0, m.start() - 400):m.start()] for m in re.finditer(pr, T)]
            c[('VIC', 'entry prints a service number' if any(re.search(r'SE-\d{8}', x[-250:]) for x in ctxs) else 'entry prints no service number')] += 1
for k, v in sorted(c.items()): print(v, k)
print('all provider-level actions on site', sum(len(v['pa']) for v in p.values()), collections.Counter(a[2] for v in p.values() for a in v['pa']))

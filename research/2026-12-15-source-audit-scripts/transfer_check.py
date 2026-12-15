"""Actions issued before the service's 'Last Service Approval Transfer Date' in the newest National Registers file:
the provider shown on the site beside these actions did not hold the service when the action was issued."""
import json, gzip, csv, io, os, collections
from lib import *
p = R + 'data/raw/acecqa-services/'; gz = sorted(x for x in os.listdir(p) if x.endswith('.gz'))[-1]
reg = {r['ServiceApprovalNumber']: r for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig'))}
S = services(); a = json.load(open(R + 'site/public/data/actions.json')); w = json.load(open(R + 'site/public/data/meta.json'))['window']
c = collections.Counter(); svc = set(); ex = []
for se, rows in a.items():
    if se not in S or se not in reg: continue
    td = reg[se]['Last Service Approval Transfer Date']
    if not td: continue
    tiso = '%s-%s-%s' % (td[6:10], td[3:5], td[0:2])
    for d, t, rg, flag, url in rows:
        if d and d < tiso:
            c[rg] += 1; svc.add(se); c['in window'] += (w['start'] <= d <= w['end']); c['type ' + t] += 1
            if len(ex) < 6 and t in ('prosecution', 'tribunal_proceedings', 'approval_cancelled'): ex.append((se, d, t, rg, 'transferred ' + tiso))
print('actions on mapped services dated before the last transfer date:', sum(v for k, v in c.items() if len(k) <= 3), 'on', len(svc), 'services')
for k, v in sorted(c.items()): print('  ', v, k)
for e in ex: print(e)

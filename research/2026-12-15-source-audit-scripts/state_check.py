"""Every action on the site: is the service in the state whose regulator published the action? (Commonwealth excluded.)"""
import json, gzip, csv, io, os, collections
from lib import *
p = R + 'data/raw/acecqa-services/'; names = {}
for gz in sorted(x for x in os.listdir(p) if x.endswith('.gz')):
    for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig')):
        names[r['ServiceApprovalNumber']] = (r['State'], gz[:10])
S = services()
a = json.load(open(R + 'site/public/data/actions.json'))
c = collections.Counter(); bad = []
for se, rows in a.items():
    for d, t, reg, flag, url in rows:
        if reg == 'CTH': continue
        st = S[se]['st'] if se in S else (names.get(se) or (None,))[0]
        k = 'same state' if st == reg else ('service in no saved National Registers copy' if st is None else 'OTHER STATE')
        c[(reg, k)] += 1
        if k == 'OTHER STATE': bad.append((se, st, reg, d, t, 'by number' if flag else 'by name', 'on map' if se in S else 'not on map'))
for k, v in sorted(c.items()): print(v, k)
for b in bad: print(b)
pv = json.load(open(R + 'site/public/data/providers.json'))
print('provider-level actions where provider has no service in that state:')
for pr, v in pv.items():
    for d, t, reg, flag, url in v['pa']:
        if reg != 'CTH' and reg not in (v['states'] or '').split('|'): print('  ', pr, v['states'], reg, d, t, flag)

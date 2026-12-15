"""WA, all actions matched by number: does the printed row agree with the National Registers entry for that SE number
(provider number, service name, postcode)? Loose number reading (accepts 'SE: 0001234', 'SE-12345')."""
import json, re, gzip, csv, io, os, difflib, collections, sys
from lib import *
rows = json.load(open('wa_raw.json'))
p = R + 'data/raw/acecqa-services/'; reg = {}
for gz in sorted(x for x in os.listdir(p) if x.endswith('.gz')):
    for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig')): reg[r['ServiceApprovalNumber']] = r
norm = lambda x: re.sub(r'[^a-z0-9]+', ' ', x.lower()).strip()
def nums(s): return {x.lstrip('0') for x in re.findall(r'(?:SE|CS)[\s:\-–]*(\d{4,9})', s)}
c = collections.Counter(); flagged = []
for se, d, t, _, flag, url in site_actions('WA'):
    if not flag: continue
    hit = [r for r in rows if r['date'] == d and se[3:].lstrip('0') in nums(r['service'])]
    if not hit: c['row not found'] += 1; flagged.append((se, d, t, 'ROW NOT FOUND')); continue
    g = reg.get(se)
    if not g: c['row found; SE in no saved National Registers copy'] += 1; continue
    best = max(hit, key=lambda r: (g['Provider Approval Number'] in r['prs'], norm(g['ServiceName']) in norm(r['service'])))
    pr_ok = g['Provider Approval Number'] in best['prs']; nm_ok = norm(g['ServiceName']) in norm(best['service'])
    sim = difflib.SequenceMatcher(None, norm(g['ServiceName']), norm(re.split(r'\(|SE[\s:\-]|,', best['service'])[0])).ratio()
    pc_ok = g['Postcode'] in best['service']; st_ok = g['State'] == 'WA'
    exact8 = bool(re.search(r'SE[\s:\-–]*' + se[3:] + r'(?!\d)', best['service']))
    k = 'agrees (provider number or name or postcode)' if st_ok and (pr_ok or nm_ok or pc_ok or sim > .6) else 'DISAGREES'
    c[k] += 1
    if not exact8: c['of which number printed short/long, repaired by project'] += 1
    if k == 'DISAGREES' or not exact8:
        flagged.append((se, d, t, k, 'exact8=%s' % exact8, 'state=%s' % g['State'], 'pr=%s nm=%s pc=%s sim=%.2f' % (pr_ok, nm_ok, pc_ok, sim)))
        if '--show' in sys.argv: print('    ', g['ServiceName'], '|', g['Suburb'], '||', best['service'][:100], best['prs'])
for k, v in c.items(): print(v, k)
for f in flagged: print(f)

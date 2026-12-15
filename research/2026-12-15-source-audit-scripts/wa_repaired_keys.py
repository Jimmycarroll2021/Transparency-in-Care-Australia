"""WA rows where the register prints a malformed approval number: is the site's SE number the same service by name?"""
import json, re, gzip, csv, io, os, difflib, sys
from lib import *
rows = json.load(open('wa_raw.json'))
p = R + 'data/raw/acecqa-services/'
names = {}
for gz in sorted(x for x in os.listdir(p) if x.endswith('.gz'))[::15] + [sorted(x for x in os.listdir(p) if x.endswith('.gz'))[-1]]:
    for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig')):
        names[r['ServiceApprovalNumber']] = (r['ServiceName'], r['Provider Approval Number'], r['State'], r['Suburb'], r['Postcode'])
norm = lambda x: re.sub(r'[^a-z0-9]+', ' ', x.lower()).strip()
show = '--show' in sys.argv
res = []
for se, d, t, _, flag, url in site_actions('WA'):
    if not flag: continue
    exact = [r for r in rows if se in r['ses'] and r['date'] == d]
    if exact: continue
    num = se[3:]; cands = [r for r in rows if r['date'] == d]
    nm = names.get(se)
    best = None
    for r in cands:
        digits = re.findall(r'\d{4,9}', r['service'])
        loose = any(x.lstrip('0') == num.lstrip('0') or x == num for x in digits)
        sim = difflib.SequenceMatcher(None, norm(nm[0]) if nm else '', norm(re.split(r'\(|SE|,', r['service'])[0])).ratio()
        contains = bool(nm) and norm(nm[0]) in norm(r['service'])
        pc_ok = bool(nm) and nm[4] in r['service']
        pr_ok = bool(nm) and nm[1] in r['prs']
        score = (loose, contains, sim)
        if best is None or score > best[0]: best = (score, r, pc_ok, pr_ok)
    (loose, contains, sim), r, pc_ok, pr_ok = best
    printed = re.findall(r'S?E?[\s:\-]*\d{4,9}', r['service'])[:1]
    res.append((se, d, t, 'num_same_ignoring_zeros=%s' % loose, 'reg_name_in_row=%s' % contains, 'sim=%.2f' % sim, 'postcode=%s' % pc_ok, 'provider=%s' % pr_ok, 'in_reg=%s' % bool(nm), printed, r['type']))
    if show: print('   ', nm, '||', r['service'][:110], '||', r['prs'])
for x in res: print(x)
print(len(res))

"""Ratings, rating dates, state, provider number, service type of every service on the site against the newest saved National Registers file."""
import gzip, csv, io, os, json, collections
from lib import *
p = R + 'data/raw/acecqa-services/'
f = sorted(x for x in os.listdir(p) if x.endswith('.gz'))[-1]
reg = {r['ServiceApprovalNumber']: r for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + f), encoding='utf-8-sig'))}
print('snapshot', f, 'rows', len(reg))
print('OverallRating values', collections.Counter(r['OverallRating'] for r in reg.values()))
LAB = {5: 'Excellent', 4: 'Exceeding NQS', 3: 'Meeting NQS', 2: 'Working Towards NQS', 1: 'Significant Improvement Required'}
S = services(); meta = json.load(open(R + 'site/public/data/meta.json'))
c = collections.Counter(); bad = []
for se, s in S.items():
    r = reg.get(se)
    if not r:
        c['not in newest snapshot'] += 1; c['not in newest, live flag %s' % s['live']] += 1
        c['not in newest, rating shown %s' % s['r']] += 1; continue
    c['checked'] += 1
    exp_r = next((k for k, v in LAB.items() if v == r['OverallRating']), 0)
    probs = []
    if exp_r != s['r']: probs.append(('rating', s['r'], r['OverallRating']))
    if (s['ri'] or '') != (r['RatingsIssued'] or ''): probs.append(('rating date', s['ri'], r['RatingsIssued']))
    if s['st'] != r['State']: probs.append(('state', s['st'], r['State']))
    if (s['pr'] or '') != r['Provider Approval Number']: probs.append(('provider', s['pr'], r['Provider Approval Number']))
    if (s['t'] or '') != r['ServiceType']: probs.append(('type', s['t'], r['ServiceType']))
    if s['n'] is not None and s['n'] != r['ServiceName'].strip(): probs.append(('name', s['n'], r['ServiceName']))
    if not s['live']: probs.append(('live flag false but in snapshot',))
    if probs: bad.append((se, probs))
    else: c['all fields match'] += 1
print(dict(c)); print('mismatching services', len(bad))
for b in bad[:25]: print(b)
print('kinds', collections.Counter(p[0] for _, ps in bad for p in ps))
print('meta total', meta['services_total'], 'placed', meta['services_placed'], 'unplaced', sum(meta['services_unplaced'].values()))
print('snapshot rows not on map', len(set(reg) - set(S)))
print('snapshot rated', sum(1 for r in reg.values() if r['OverallRating'] in LAB.values()), 'by state', collections.Counter(r['State'] for r in reg.values()))

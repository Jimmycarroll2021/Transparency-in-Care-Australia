"""VIC: own text extraction of the saved VECRA period pages against every VIC action on the site."""
import glob, re, collections, json
from lib import *
recs = []
for f in sorted(glob.glob(R + 'data/raw/vecra-enforcement/2026-12-09T1809Z-*-2026.html')):
    slug = f.split('Z-')[1][:-5]
    L = text_of(f)
    idx = [i for i, l in enumerate(L) if l.lower().startswith('service approval number')]
    for n, i in enumerate(idx):
        end = idx[n + 1] if n + 1 < len(idx) else len(L)
        blk = L[i:end]
        joined = ' '.join(blk)
        se = re.search(r'SE-\d{8}', joined)
        # the block of the next entry begins with "Service:" a few lines before its approval number
        cut = next((k for k, l in enumerate(blk) if k > 0 and l.lower().startswith('service:')), len(blk))
        body = blk[:cut]
        dates = [d for l in body for d in long_dates(l) if LONG.fullmatch(l.strip())]
        tline = next((l for l in body if re.search(r'notice|direction|suspen|cancel|amend|undertaking|condition|prohibit', l, re.I) and not l.lower().startswith(('due to', 'section', 'regulation'))), None)
        recs.append({'se': se.group(0) if se else None, 'dates': dates, 'type': tline, 'file': slug})
print('raw entries', len(recs), collections.Counter(r['file'] for r in recs))
print('printed types', collections.Counter(r['type'] for r in recs))
MAP = {'compliance notice issued': 'compliance_notice', 'emergency action notice issued': 'emergency_action_notice', 'compliance direction issued': 'compliance_direction'}
site = site_actions('VIC'); ok = 0; bad = []
pool = list(recs)
for se, d, t, reg, flag, url in site:
    hit = [r for r in pool if r['se'] == se and d in r['dates'] and url.endswith(r['file'])]
    if hit:
        pool.remove(hit[0]); ok += 1
        bad += [('TYPE', se, d, t, hit[0]['type'])] if MAP.get((hit[0]['type'] or '').lower()) != t else []
    else: bad.append(('NOHIT', se, d, t, url[-30:], [(r['dates'], r['type'], r['file']) for r in recs if r['se'] == se]))
print('site VIC', len(site), 'key+date+page found', ok)
for b in bad: print(b)
json.dump(recs, open('vic_raw.json', 'w'))

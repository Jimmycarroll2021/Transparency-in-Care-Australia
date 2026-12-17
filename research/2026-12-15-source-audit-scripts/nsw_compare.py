"""Every NSW action on the site against nsw_raw.json (own pdftotext extraction)."""
import json, collections, re
site = json.load(open('/mnt/ai/Transparency-in-Care-Australia/site/public/data/actions.json'))
raw = json.load(open('nsw_raw.json'))
by = collections.defaultdict(list)
for r in raw: by[r['key']].append(r)
checked = matched = 0; bad = []; urls = collections.Counter()
for se, rows in site.items():
    pool = list(by.get(se, []))
    for d, t, reg, flag, url in rows:
        if reg != 'NSW': continue
        checked += 1
        fslug = re.sub(r'[^a-z0-9]+', '-', url.split('/')[-1][:-4].lower()).strip('-')
        hit = [r for r in pool if r['date'] == d and t in r['type'] and r['file'] == fslug]
        if hit: matched += 1; pool.remove(hit[0]); urls[fslug] += 1
        else:
            near = [(r['date'], r['type'], r['file']) for r in by.get(se, [])]
            bad.append((se, d, t, fslug, near))
print('checked', checked, 'matched (key+date+type+file)', matched, 'unmatched', len(bad))
for b in bad[:40]: print(b)
# raw service rows not on site
onsite = collections.Counter((se, d, t) for se, rows in site.items() for d, t, reg, f, u in rows if reg == 'NSW')
miss = [r for r in raw if r['key'].startswith('SE') and not onsite.get((r['key'], r['date'], (r['type'] or ['?'])[0]))]
print('raw SE rows with no site action of same key/date/type:', len(miss), 'of', sum(1 for r in raw if r['key'].startswith('SE')))
json.dump(miss, open('nsw_raw_not_on_site.json', 'w'))

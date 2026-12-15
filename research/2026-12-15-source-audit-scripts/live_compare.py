"""Live copies (read 2026-12-15, scratch only) against the saved copies and the site."""
import hashlib, json, re, csv, io, gzip, os, subprocess, collections
from lib import *
h = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
RAW = R + 'data/raw/'
print('live site actions.json == repo:', h('live/site-actions.json') == h(R + 'site/public/data/actions.json'), '| meta:', h('live/site-meta.json') == h(R + 'site/public/data/meta.json'), '| llms:', h('live/site-llms.txt') == h(R + 'site/public/llms.txt'))
for live, saved in [('vic-september-2026.html', 'vecra-enforcement/2026-12-09T1809Z-september-2026.html'), ('vic-june-2026.html', 'vecra-enforcement/2026-12-09T1809Z-june-2026.html'), ('vic-index.html', 'vecra-enforcement/2026-12-09T1809Z-index.html'),
                    ('qld.html', 'qld-enforcement/2026-12-10T2244Z.html'), ('sa-current.html', 'sa-enforcement/2026-12-10T2244Z-current-compliance-action.html'), ('sa-2022-23.html', 'sa-enforcement/2026-12-10T2244Z-historical-compliance-action-2022-23.html'),
                    ('sa-copyright.html', 'sa-enforcement/2026-12-10T2244Z-copyright-disclaimer.html'), ('tas.html', 'tas-enforcement/2026-10-29T0819Z.html'),
                    ('nsw-old-q3-2425.pdf', 'nsw-enforcement/2026-10-29T0718Z-q3-service-enforcement-action-information-2024-2025.pdf'), ('nsw-old-q4-2526.pdf', 'nsw-enforcement/2026-10-29T0718Z-q4-services-enforcement-action-information-2025-2026.pdf')]:
    same = h('live/' + live) == h(RAW + saved)
    extra = ''
    if not same and live.endswith('.html'):
        a, b = text_of('live/' + live), text_of(RAW + saved)
        A, B = collections.Counter(a), collections.Counter(b)
        extra = 'text lines live %d saved %d; lines only live %d, only saved %d' % (len(a), len(b), sum((A - B).values()), sum((B - A).values()))
        se_l, se_s = collections.Counter(re.findall(r'SE[\s\-–]*\d{8}', ' '.join(a))), collections.Counter(re.findall(r'SE[\s\-–]*\d{8}', ' '.join(b)))
        extra += '; SE mentions live %d saved %d, only live %d, only saved %d' % (sum(se_l.values()), sum(se_s.values()), sum((se_l - se_s).values()), sum((se_s - se_l).values()))
    if live.endswith('.pdf'):
        n = lambda p: len(re.findall(r'\bSE-\s?\d{8}\b', subprocess.run(['pdftotext', '-layout', p, '-'], capture_output=True, text=True).stdout))
        extra = 'SE rows live %d saved %d; bytes live %d saved %d' % (n('live/' + live), n(RAW + saved), os.path.getsize('live/' + live), os.path.getsize(RAW + saved))
    print(live, 'byte-identical' if same else 'DIFFERS', extra)
# live National Registers export against the site's ratings
LAB = {5: 'Excellent', 4: 'Exceeding NQS', 3: 'Meeting NQS', 2: 'Working Towards NQS', 1: 'Significant Improvement Required'}
live = {r['ServiceApprovalNumber']: r for r in csv.DictReader(io.TextIOWrapper(open('live/acecqa-services.csv', 'rb'), encoding='utf-8-sig'))}
S = services(); c = collections.Counter()
for se, s in S.items():
    r = live.get(se)
    if not r: c['on site, not in live export'] += 1; continue
    er = next((k for k, v in LAB.items() if v == r['OverallRating']), 0)
    c['rating and date same' if (er == s['r'] and (s['ri'] or '') == r['RatingsIssued']) else 'rating or date changed since capture'] += 1
print('live export rows', len(live), dict(c), '| in live, not on site', len(set(live) - set(S)))

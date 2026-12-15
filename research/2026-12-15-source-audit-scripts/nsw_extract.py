"""Independent NSW extraction: pdftotext -layout (poppler), not the project's pdfplumber parser.
Writes nsw_raw.json: one record per printed SE-/PR- row: key, date, type guess, file slug."""
import subprocess, re, json, glob, os
RAW = '/mnt/ai/Transparency-in-Care-Australia/data/raw/nsw-enforcement'
KEY = re.compile(r'\b((?:SE|PR)-\s?\d{8})\b')
MON = {m: i + 1 for i, m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split())}
D1 = re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b')
D2 = re.compile(r'\b(\d{1,2})-([A-Za-z]{3})-(\d{2})\b')
def date_in(s):
    c = []
    m = D1.search(s)
    if m: c.append((m.start(), '%s-%02d-%02d' % (m.group(3), int(m.group(2)), int(m.group(1)))))
    m = D2.search(s)
    if m and m.group(2).lower() in MON: c.append((m.start(), '20%s-%02d-%02d' % (m.group(3), MON[m.group(2).lower()], int(m.group(1)))))
    return min(c)[1] if c else None
def kind(text):
    t = re.sub(r'\s+', ' ', text.lower())
    hits = [k for k, pat in [('compliance_notice', 'compliance notice'), ('emergency_action_notice', 'emergency action'),
            ('enforceable_undertaking', 'enforceable undertaking'), ('approval_suspended', 'suspen'), ('approval_cancelled', 'cancel')] if pat in t]
    return hits
out, stats = [], {}
for pdf in sorted(glob.glob(RAW + '/*.pdf')):
    slug = os.path.basename(pdf).split('Z-', 1)[1][:-4]
    txt = subprocess.run(['pdftotext', '-layout', pdf, '-'], capture_output=True, text=True, check=True).stdout
    detail_col, cur, n = None, None, 0
    for ln in txt.split('\n'):
        if 'Details of' in ln and ('Service' in ln or 'Provider' in ln):
            detail_col = ln.find('Details of'); continue
        m = KEY.search(ln)
        if m and not re.search(r'period of|suspension is', ln[:m.start()].lower()[-40:]):
            if cur: out.append(cur)
            n += 1
            cur = {'key': m.group(1).replace(' ', ''), 'date': date_in(ln[m.end():]) or date_in(ln), 'file': slug,
                   'after_key': ln[m.end():m.end() + 28], 'details': '', 'nlines': 0}
        if cur:
            cur['nlines'] += 1
            if not cur['date']: cur['date'] = date_in(ln)
            if detail_col is not None and len(ln) > detail_col - 8: cur['details'] += ' ' + ln[max(0, detail_col - 8):].strip()
    if cur: out.append(cur)
    stats[slug] = n
for r in out:
    f = r['file']
    if 'cancellations' in f: r['type'] = ['approval_cancelled']
    elif 'suspensions' in f: r['type'] = ['approval_suspended']
    elif '2024-2025' in f: r['type'] = kind(r['after_key']) or kind(r['details'])
    else: r['type'] = kind(r['details'])
json.dump(out, open('nsw_raw.json', 'w'))
for k, v in stats.items(): print(v, k)
import collections
print('total', len(out), 'no date', sum(1 for r in out if not r['date']), collections.Counter(tuple(r['type']) for r in out))

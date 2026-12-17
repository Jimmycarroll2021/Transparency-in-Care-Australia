"""Key-matched actions in SA, VIC and NSW: does the printed entry agree with the National Registers entry for that SE number
(provider number where printed, else service name)? Flags candidates for a false join or a since-transferred service."""
import re, glob, json, gzip, csv, io, os, collections, difflib, subprocess, sys
from bs4 import BeautifulSoup
from lib import *
p = R + 'data/raw/acecqa-services/'; reg = {}
for gz in sorted(x for x in os.listdir(p) if x.endswith('.gz')):
    for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig')): reg[r['ServiceApprovalNumber']] = r
norm = lambda x: re.sub(r'[^a-z0-9]+', ' ', x.lower().replace('’', "'")).strip()
sim = lambda a, b: difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()
show = '--show' in sys.argv
def report(tag, items):
    c = collections.Counter(k for k, *_ in items); print(tag, dict(c))
    for k, *rest in items:
        if k.startswith('DISAGREE'): print('   ', k, *(rest if show else rest[:4]))
# SA
out = []
for f in glob.glob(R + 'data/raw/sa-enforcement/2026-12-10T2244Z-*.html'):
    url = json.load(open(f + '.meta.json'))['url']
    L = text_of(f); T = '\n'.join(L)
    for se, d, t, _, flag, u in site_actions('SA'):
        if u != url or not flag: continue
        g = reg.get(se)
        if not g: out.append(('SE in no saved National Registers copy', se, d, t)); continue
        ms = list(re.finditer(r'SE[\s\-–]*0*' + se[3:].lstrip('0') + r'\b', T))
        ok = False; ctxs = []
        for m in ms:
            ctx = T[max(0, m.start() - 120):m.start() + 330]; head = T[:m.start()].split('\n')[-1]
            ctxs.append(head[:60])
            if g['Provider Approval Number'] in re.sub(r'PR[\s\-–]*', 'PR-', ctx) or sim(g['ServiceName'], head) > .7 or norm(g['ServiceName']) in norm(ctx): ok = True
        out.append(('agrees' if ok else 'DISAGREES', se, d, t, g['State'], g['ServiceName'], ctxs[:2]))
report('SA', out)
# VIC
out = []
for f in sorted(glob.glob(R + 'data/raw/vecra-enforcement/2026-12-09T1809Z-*-2026.html')):
    T = '\n'.join(text_of(f)); slug = f.split('Z-')[1][:-5]
    for se, d, t, _, flag, u in site_actions('VIC'):
        if not u.endswith(slug): continue
        g = reg.get(se)
        if not g: out.append(('SE in no saved National Registers copy', se, d, t)); continue
        ok = False; ctxs = []
        for m in re.finditer(se, T):
            ctx = T[max(0, m.start() - 300):m.start() + 200]; ctxs.append(ctx[-380:-200].replace('\n', ' | '))
            if g['Provider Approval Number'] in ctx or norm(g['ServiceName']) in norm(ctx): ok = True
        out.append(('agrees' if ok else 'DISAGREES', se, d, t, g['State'], g['ServiceName'], ctxs[:1]))
report('VIC', out)
# NSW: the name column wraps over lines; compare the registered name's words with the words printed in the row block
out = []
blocks = collections.defaultdict(str)
for pdf in sorted(glob.glob(R + 'data/raw/nsw-enforcement/*.pdf')):
    txt = subprocess.run(['pdftotext', '-layout', pdf, '-'], capture_output=True, text=True).stdout
    cur = None
    for ln in txt.split('\n'):
        m = re.search(r'\b(SE-\s?\d{8})\b', ln)
        if m: cur = m.group(1).replace(' ', '')
        if cur: blocks[cur] += ' ' + ln
seen = set()
for se, d, t, _, flag, u in site_actions('NSW'):
    if se in seen: continue
    seen.add(se); g = reg.get(se)
    if not g: out.append(('SE in no saved National Registers copy', se, d, t)); continue
    words = [w for w in norm(g['ServiceName']).split() if len(w) > 2]; b = norm(blocks[se])
    share = sum(1 for w in words if w in b) / max(1, len(words))
    sub = norm(g['Suburb']) in b
    out.append(('agrees' if (share >= .5 or sub) and g['State'] == 'NSW' else 'DISAGREES', se, d, t, g['State'], g['ServiceName'], g['Suburb'], '%.2f' % share, blocks[se][:150]))
report('NSW (services)', out)

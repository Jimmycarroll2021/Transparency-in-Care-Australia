import re, json, collections
from bs4 import BeautifulSoup
R = '/mnt/ai/Transparency-in-Care-Australia/'
MON = {m: i + 1 for i, m in enumerate('january february march april may june july august september october november december'.split())}
def text_of(path):
    s = BeautifulSoup(open(path, encoding='utf-8', errors='replace').read(), 'lxml')
    for t in s(['script', 'style']): t.decompose()
    m = s.find('main') or s.body
    txt = m.get_text('\n').replace('​', '').replace('\xa0', ' ')
    return [l.strip() for l in txt.split('\n') if l.strip()]
LONG = re.compile(r'(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s*(January|February|March|April|May|June|July|August|September|October|November|December),?\s+(\d{4})\b', re.I)
def long_dates(s): return ['%s-%02d-%02d' % (y, MON[m.lower()], int(d)) for d, m, y in LONG.findall(s)]
def site_actions(reg):
    a = json.load(open(R + 'site/public/data/actions.json'))
    return [(se, *r) for se, rows in a.items() for r in rows if r[2] == reg]
def services():
    sv = json.load(open(R + 'site/public/data/services.json')); F = sv['fields']
    return {r[0]: dict(zip(F, r)) for r in sv['rows']}

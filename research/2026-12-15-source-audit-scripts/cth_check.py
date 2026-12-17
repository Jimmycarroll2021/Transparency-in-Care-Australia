"""Commonwealth (all name-only): each site action against a printed entry whose heading is the National Registers
service name, with the same date and a matching sanction type."""
import re, json, gzip, csv, io, os, collections, sys, difflib
from bs4 import BeautifulSoup
from lib import *
ents = []
for role, url in [('current', 'https://www.education.gov.au/early-childhood/providers/compliance-and-enforcement/enforcement-action-register'), ('past', 'https://www.education.gov.au/early-childhood/providers/compliance-and-enforcement/enforcement-action-register/past-registers')]:
    s = BeautifulSoup(open(R + 'data/raw/cth-ccs-enforcement/2026-10-29T0749Z-%s.html' % role, encoding='utf-8', errors='replace').read(), 'lxml')
    for dl in s.find_all('dl'):
        h = dl.find_previous('h2'); cont = dl.parent
        while cont is not None and h not in cont.descendants: cont = cont.parent
        blk = re.sub(r'\s+', ' ', dl.parent.get_text(' ', strip=True))
        f = {dt.get_text(' ', strip=True).rstrip(':'): re.sub(r'\s+', ' ', dt.find_next_sibling('dd').get_text(' ', strip=True)) for dt in dl.find_all('dt')}
        # text between this dl and the next h2 holds the dates
        tail = []
        for el in dl.find_all_next():
            if el.name == 'h2': break
            if el.name in ('p', 'li', 'div', 'span', 'time', 'td') and not el.find(['p', 'li', 'div']): tail.append(el.get_text(' ', strip=True))
        ents.append({'role': role, 'url': url, 'head': re.sub(r'\s+', ' ', h.get_text(' ', strip=True)), 'f': f, 'tail': ' | '.join(tail)[:600], 'dates': long_dates(' '.join(tail) + ' ' + blk)})
if '--dump' in sys.argv:
    e = ents[5]; print({k: v for k, v in e.items() if k != 'head'}); sys.exit()
print('entries', collections.Counter(e['role'] for e in ents)); print(collections.Counter(e['f'].get('Type of sanction') for e in ents).most_common(20))
p = R + 'data/raw/acecqa-services/'; gz = sorted(x for x in os.listdir(p) if x.endswith('.gz'))[-1]
reg = {r['ServiceApprovalNumber']: r for r in csv.DictReader(io.TextIOWrapper(gzip.open(p + gz), encoding='utf-8-sig'))}
norm = lambda x: re.sub(r'[^a-z0-9]+', ' ', x.lower().replace('pty limited', 'pty ltd').replace('’', "'")).strip()
for se, d, t, _, flag, u in site_actions('CTH'):
    g = reg.get(se)
    hit = [e for e in ents if e['url'] == u and d in e['dates'] and g and norm(g['ServiceName']) == norm(e['head'])]
    loose = [e for e in ents if e['url'] == u and d in e['dates'] and g and difflib.SequenceMatcher(None, norm(g['ServiceName']), norm(e['head'])).ratio() > .8]
    e = (hit or loose or [None])[0]
    if not e: print('NOT FOUND', se, d, t, u[-14:], bool(g)); continue
    prov_ok = norm(g['ProviderLegalName']) == norm(e['f'].get('Provider', '').split(' - ABN')[0])
    loc_ok = norm(g['Suburb']) in norm(e['f'].get('Location', '')) and g['State'] in e['f'].get('Location', '')
    same_name_in_reg = sum(1 for r in reg.values() if norm(r['ServiceName']) == norm(g['ServiceName']))
    print(se, d, t, 'name_exact=%s provider_name=%s suburb_state=%s services_with_this_name_in_register=%d |' % (bool(hit), prov_ok, loc_ok, same_name_in_reg), e['f'].get('Type of sanction'))

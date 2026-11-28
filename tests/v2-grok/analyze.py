import json, collections
rows = json.load(open('sweep_rows.json'))
key = lambda r: (r['alpha'], r['beta'], r['kappa'], r['rate'], r['depth'], r['weak'])
base = {key(r): r for r in rows if r['scn'] == 'none'}
single = [r for r in rows if r['scn'] in ('crisis', 'ego', 'tribal') and r['alpha'] > 0]
def rec(r):
    b = base[key(r)]['finalMeanO']
    return (r['finalMeanO'] - b) <= max(0.005, 0.25 * (r['peakMeanO'] - b))
out = {}
for beta in (0, 0.1, 0.25, 0.5, 1.0):
    g = [r for r in single if r['beta'] == beta]; out[f'beta={beta}'] = f"{sum(map(rec, g))}/{len(g)}"
print('recovery to quiet baseline within 300 s (single 14 s scenario):', out)
g = [r for r in single if r['beta'] == 0.25 and not rec(r)]
print('beta=0.25 not recovered:', len(g), collections.Counter((r['alpha'], r['rate']) for r in g).most_common(8))
for rate in (0.05, 0.18, 0.6):
    g = [r for r in single if r['rate'] == rate and r['beta'] > 0]; print(' rate', rate, 'beta>0', f"{sum(map(rec, g))}/{len(g)}")
c = [r for r in rows if not r['weak'] and r['alpha'] > 0 and r['beta'] > 0 and r['clampHits'] > 0]
print('clamp hits alpha>0,beta>0 default constants:', len(c), collections.Counter((r['scn'], r['alpha'], r['beta']) for r in c).most_common(10))
print('  by kappa:', collections.Counter(r['kappa'] for r in c))
base_eq = {b: [base[k]['finalMeanO'] for k in base if k[1] == b and not k[5]] for b in (0, 0.1, 0.25, 0.5, 1)}
print('quiet-baseline origin mean|o| after 330 s by beta:', {b: (round(min(v), 4), round(max(v), 4)) for b, v in base_eq.items()})
s = [r for r in rows if r['scn'] == 'sustained' and not r['weak'] and r['alpha'] > 0]
for beta in (0, 0.1, 0.25, 0.5, 1.0):
    g = [r['maxO'] for r in s if r['beta'] == beta]; print(' sustained beta', beta, 'max|o| median/max', round(sorted(g)[len(g)//2], 3), round(max(g), 3))
w = [r for r in rows if r['weak']]
print('weak corner clamp-hit runs:', sum(r['clampHits'] > 0 for r in w), '/', len(w), ' alpha=0 weak:', sum(r['clampHits'] > 0 for r in w if r['alpha'] == 0), '/', sum(r['alpha'] == 0 for r in w))

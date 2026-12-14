"""Build EduPersonalBench Class A (authentic) observations from SPHERE (CRAN spheredata 0.1.3).
Outputs data/edupersonal/classA_sphere_obs.jsonl (derived: ids+option+correct only; no demographics, no item text)."""
import sys, json, hashlib, os
sys.path.insert(0, '.deps-m24')
import pyreadr
D = 'data/raw/sphere_cran/x/spheredata/data/'
TESTS = ['FCI', 'FMCE', 'FMCI', 'RRMCS', 'MWCS', 'TCE', 'STPFASL']
ids = pyreadr.read_r(D + 'demographic.rda')['demographic']['STUDID'].tolist()

def split(sid):  # learner-level, deterministic, 60/20/20
    h = int(hashlib.sha256(('m24-v1|' + sid).encode()).hexdigest(), 16) % 10
    return 'train' if h < 6 else 'dev' if h < 8 else 'test'

n = 0
os.makedirs('data/edupersonal', exist_ok=True)
with open('data/edupersonal/classA_sphere_obs.jsonl', 'w') as out:
    for t in TESTS:
        df = pyreadr.read_r(D + t + '.rda')[t]
        key = pyreadr.read_r(D + t + 'key.rda')[t + 'key'].iloc[0]
        for i, sid in enumerate(ids):
            for pos, col in enumerate(df.columns):
                v = df.iloc[i][col]
                if v != v or v is None:
                    continue
                out.write(json.dumps({'case_id': f'A-SPHERE-{t}-{sid}-{pos+1}', 'provenance': 'A',
                    'source': 'SPHERE/spheredata-0.1.3', 'learner': sid, 'test': t, 'item': col,
                    'position': pos + 1, 'response': str(v), 'key': str(key[col]),
                    'correct': int(str(v) == str(key[col])), 'split': split(sid)}) + '\n')
                n += 1
print('observations', n)

"""EXP-1 offline baselines on Class A (SPHERE): predict correctness of later items (pos>half) in a test from
earlier items, learners held out. Fit on train, select on dev, report test. Within-test item order only (weak sequence)."""
import json, collections, math, sys
import numpy as np
rows = [json.loads(l) for l in open('data/edupersonal/classA_sphere_obs.jsonl')]
by = collections.defaultdict(dict)
for r in rows: by[(r['learner'], r['test'])][r['position']] = r
sp = {r['learner']: r['split'] for r in rows}
def auc(y, s):
    y = np.array(y); s = np.array(s); o = s.argsort(); r = np.empty(len(s)); r[o] = np.arange(1, len(s)+1)
    # average ties
    for v in np.unique(s):
        m = s == v
        if m.sum() > 1: r[m] = r[m].mean()
    p = y.sum(); n = len(y)-p
    return (r[y==1].sum()-p*(p+1)/2)/(p*n)
item_p = collections.defaultdict(list)
for r in rows:
    if r['split']=='train': item_p[(r['test'], r['item'])].append(r['correct'])
imean = {k: (sum(v)+1)/(len(v)+2) for k, v in item_p.items()}
def feats(split, ev):
    Y, X = [], []
    for (lid, t), seq in by.items():
        if sp[lid] != split: continue
        L = max(seq); h = L // 2
        prior = [seq[p]['correct'] for p in range(1, h+1) if p in seq]
        if not prior: continue
        pc = (sum(prior)+0.5)/(len(prior)+1)
        for p in range(h+1, L+1):
            if p not in seq: continue
            Y.append(seq[p]['correct']); im = imean[(t, seq[p]['item'])]
            X.append((im, pc, math.log(im/(1-im)), math.log(pc/(1-pc))))
    return np.array(Y), np.array(X)
def fit_lr(X, y, it=2000, lr=0.1):
    Z = np.c_[np.ones(len(X)), X[:, 2:]]; w = np.zeros(Z.shape[1])
    for _ in range(it):
        p = 1/(1+np.exp(-Z@w)); w -= lr*Z.T@(p-y)/len(y)
    return w
ytr, Xtr = feats('train', 0); w = fit_lr(Xtr, ytr)
out = {}
for s in ['dev', 'test']:
    y, X = feats(s, 0); Z = np.c_[np.ones(len(X)), X[:, 2:]]
    out[s] = {'n': int(len(y)), 'base_rate': float(y.mean()),
              'auc_item_mean': auc(y, X[:, 0]), 'auc_learner_prior': auc(y, X[:, 1]),
              'auc_item+learner_LR(PFA-like)': auc(y, Z@w)}
print(json.dumps(out, indent=1))

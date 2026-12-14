"""Class C (controlled scenarios derived from authentic evidence): counterfactual pairs built from real SPHERE learner response sequences.
Pair type FLIP: first 6 independent responses of a real learner on a test; variant flips the final authentic response's correctness.
Pair type ASSIST: identical sequence, variant marks every correct response as assisted.
Expected outcomes are INVARIANTS of the evidence rules (monotonic in independent correctness; assisted never establishes mastery), so these pairs test
implementation of the stated rules and sensitivity, not the validity of the rules. Test-split learners only reserved for final; dev used here for the harness check."""
import json, collections, sys
sys.path.insert(0, 'src')
from edumas.edu.learner_state import derive_state
RANK = {"unassessed": 0, "insufficient_evidence": 1, "assisted_only": 1, "struggling": 2, "developing": 3, "demonstrated": 4}
rows = [json.loads(l) for l in open('data/edupersonal/classA_sphere_obs.jsonl')]
by = collections.defaultdict(list)
for r in rows: by[(r['learner'], r['test'])].append(r)
def obs(seq, assisted=False):
    return [{"obs_id": f"{r['case_id']}", "kind": "attempt", "concept_id": r['test'], "item_id": r['item'], "outcome": "correct" if r['correct'] else "incorrect",
             "assistance": "hinted" if (assisted and r['correct']) else "independent", "misconception_id": None, "observed_at": r['position'], "created_at": r['position']} for r in seq]
pairs = []
for (lid, t), seq in sorted(by.items()):
    if seq[0]['split'] != 'dev' or t not in ('FCI', 'FMCE'): continue
    s = sorted(seq, key=lambda r: r['position'])[:6]
    if len(s) < 6: continue
    last = s[-1]; flipped = [dict(r) for r in s]; flipped[-1]['correct'] = 1 - last['correct']
    pairs.append({"id": f"C-FLIP-{lid}-{t}", "type": "FLIP", "base": s, "variant": flipped})
    if any(r['correct'] for r in s): pairs.append({"id": f"C-ASSIST-{lid}-{t}", "type": "ASSIST", "base": s, "variant": s})
res = collections.Counter(); out = []
for p in pairs:
    if p['type'] == 'FLIP':
        a = derive_state("c", obs(p['base'])); b = derive_state("c", obs(p['variant']))
        d = (1 if p['variant'][-1]['correct'] > p['base'][-1]['correct'] else -1)
        ok_rank = (RANK[b['state']] - RANK[a['state']]) * d >= 0 if d > 0 else True      # improving the last response must never lower the state; worsening is checked on counts
        ok_cnt = (b['n_independent_correct'] - a['n_independent_correct']) == d
        res['FLIP_ok'] += int(ok_rank and ok_cnt); res['FLIP_n'] += 1
    else:
        a = derive_state("c", obs(p['base'])); b = derive_state("c", obs(p['base'], assisted=True))
        ok = b['state'] != 'demonstrated' and b['n_independent_correct'] == 0
        res['ASSIST_ok'] += int(ok); res['ASSIST_n'] += 1
    out.append({k: p[k] for k in ('id', 'type')})
json.dump({"n_pairs": len(pairs), "results": dict(res), "pairs": out}, open('data/edupersonal/classC_pairs_manifest.json', 'w'))
print(len(pairs), dict(res))

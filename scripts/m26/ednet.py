"""EdNet KT1 learner-model comparison (reports/EDUMAS3_M26/EDNET_PROTOCOL.md). No language model. Run isolated:
  .venv/bin/python -I scripts/m26/ednet.py
Structural parameters from train students; every model's final logistic layer from dev students; results on test students."""
from __future__ import annotations
import csv, hashlib, io, json, math, sys, time, zipfile
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / ".deps-m24")]
import numpy as np
from edumas.edu.learner_state import derive_state

D = ROOT / "data/raw/ednet/download"; OUT = ROOT / "evidence/m26/ednet"
N = {"train": 20_000, "dev": 3_000, "test": 5_000}; MIN_LEN, MAX_LEN = 20, 300
STATES = ["unassessed", "insufficient_evidence", "struggling", "developing", "demonstrated", "needs_review"]


def questions():
    with zipfile.ZipFile(D / "EdNet-Contents.zip") as z:
        rows = csv.DictReader(io.StringIO(z.read("contents/questions.csv").decode()))
        return {r["question_id"]: (r["correct_answer"], int(r["part"]), tuple(t for t in r["tags"].split(";") if t and t != "-1")) for r in rows}


def split_of(name: str) -> str:
    x = int(hashlib.sha256(("ednet|" + name).encode()).hexdigest()[:8], 16) % 100
    return "train" if x < 70 else ("dev" if x < 80 else "test")


def load(Q):
    """Deterministic sample: students in hash order within each split until the quota is full. Each student = list of sittings, each a list of (question, correct, seconds)."""
    out = {s: [] for s in N}; skipped_rows = 0
    with zipfile.ZipFile(D / "EdNet-KT1.zip") as z:
        names = sorted((n for n in z.namelist() if n.startswith("KT1/u") and n.endswith(".csv")), key=lambda n: hashlib.sha256(("order|" + n).encode()).hexdigest())
        for n in names:
            s = split_of(n)
            if len(out[s]) >= N[s]:
                if all(len(out[k]) >= N[k] for k in N): break
                continue
            if z.getinfo(n).file_size < 600: continue      # cannot hold MIN_LEN rows
            rows = []
            for r in csv.DictReader(io.StringIO(z.read(n).decode())):
                q = Q.get(r["question_id"])
                if q is None or not q[2] or r["user_answer"] not in ("a", "b", "c", "d"): skipped_rows += 1; continue
                rows.append((int(r["timestamp"]), r["solving_id"], r["question_id"], int(r["user_answer"] == q[0])))
            if len(rows) < MIN_LEN: continue
            rows.sort(key=lambda x: x[0]); rows = rows[:MAX_LEN]; sittings = []; last = None
            for ts, sid, qid, c in rows:
                if sid != last: sittings.append([]); last = sid
                sittings[-1].append((qid, c, ts / 1000.0))
            out[s].append(sittings)
    assert all(len(out[k]) == N[k] for k in N), {k: len(v) for k, v in out.items()}
    return out, skipped_rows


logit = lambda p: math.log(p / (1 - p))
sigmoid = lambda z: 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def item_difficulty(train):
    n, c = defaultdict(int), defaultdict(int)
    for u in train:
        for s in u:
            for q, y, _ in s: n[q] += 1; c[q] += y
    base = sum(c.values()) / sum(n.values())
    return {q: logit((c[q] + 10 * base) / (n[q] + 10)) for q in n}, logit(base), base


def fit_pfa(train, Q, diff, base_logit, skills, iters=300, lr=0.5):
    """logit = w0 + w1*difficulty + mean over the question's concepts of (b_k + g_k*log1p(successes) + r_k*log1p(failures)). Fitted on train, full batch, AdaGrad."""
    row_i, sk, s_f, f_f, wt, D_, Y = [], [], [], [], [], [], []; i = 0
    for u in train:
        s, f = defaultdict(int), defaultdict(int)
        for sitting in u:
            for q, y, _ in sitting:
                tags = Q[q][2]
                for t in tags:
                    k = skills[t]; row_i.append(i); sk.append(k); s_f.append(math.log1p(s[k])); f_f.append(math.log1p(f[k])); wt.append(1 / len(tags))
                D_.append(diff.get(q, base_logit)); Y.append(y); i += 1
            for q, y, _ in sitting:
                for t in Q[q][2]: (s if y else f)[skills[t]] += 1
    row_i, sk = np.array(row_i), np.array(sk); s_f, f_f, wt = np.array(s_f), np.array(f_f), np.array(wt); D_, Y = np.array(D_), np.array(Y, float)
    K, n = len(skills), len(Y); w = np.array([0.0, 1.0]); b, g, r = np.zeros(K), np.zeros(K), np.zeros(K)
    acc = [np.full(2, 1e-8), np.full(K, 1e-8), np.full(K, 1e-8), np.full(K, 1e-8)]
    for _ in range(iters):
        z = w[0] + w[1] * D_ + np.bincount(row_i, weights=wt * (b[sk] + g[sk] * s_f + r[sk] * f_f), minlength=n)
        e = sigmoid(z) - Y
        grads = [np.array([e.mean(), (e * D_).mean()])]
        ew = e[row_i] * wt; cnt = np.maximum(np.bincount(sk, weights=wt, minlength=K), 1)
        grads += [np.bincount(sk, weights=ew, minlength=K) / cnt, np.bincount(sk, weights=ew * s_f, minlength=K) / cnt, np.bincount(sk, weights=ew * f_f, minlength=K) / cnt]
        for p, gr, a in zip((w, b, g, r), grads, acc):
            a += gr ** 2; p -= lr * gr / np.sqrt(a)
    return w, b, g, r


GRID = np.array([(l0, t, gu, sl) for l0 in (.2, .4, .6, .8) for t in (.01, .05, .15) for gu in (.1, .2, .3, .4) for sl in (.05, .15, .3)])


def fit_bkt(train, Q, skills, max_students=6000):
    """Per concept, the (L0, learn, guess, slip) of a fixed grid with the highest train likelihood."""
    L0, T, G, S = GRID.T; K = len(skills); ll = np.zeros((K, len(GRID))); seen = np.zeros(K)
    for u in train[:max_students]:
        mastery = {}
        for sitting in u:
            for q, y, _ in sitting:
                for t in Q[q][2]:
                    k = skills[t]; m = mastery.get(k, L0)
                    p = m * (1 - S) + (1 - m) * G
                    ll[k] += np.log(p if y else 1 - p); seen[k] += 1
                    post = m * (1 - S) / p if y else m * S / (1 - p)
                    mastery[k] = post + (1 - post) * T
    glob = GRID[ll.sum(0).argmax()]
    return np.array([GRID[ll[k].argmax()] if seen[k] >= 200 else glob for k in range(K)])


def replay(students, Q, diff, base_logit, skills, pfa, bkt):
    """One row per prediction. All questions of a sitting are predicted before any of them updates the history."""
    w, b, g, r = pfa
    rows = defaultdict(list)
    for ui, u in enumerate(students):
        s, f, mastery = defaultdict(int), defaultdict(int), {}
        hist = defaultdict(list); state = {}; last_ts = {}
        n_done = n_right = 0; asked = set()
        for sitting in u:
            for q, y, ts in sitting:
                tags = Q[q][2]; ks = [skills[t] for t in tags]; d = diff.get(q, base_logit)
                rows["y"].append(y); rows["u"].append(ui); rows["d"].append(d); rows["n"].append(n_done); rows["rep"].append(q in asked); rows["part"].append(Q[q][1])
                acc = (n_right + 1) / (n_done + 2); rows["acc"].append((logit(acc), math.log1p(n_done)))
                z = w[0] + w[1] * d + sum(b[k] + g[k] * math.log1p(s[k]) + r[k] * math.log1p(f[k]) for k in ks) / len(ks); rows["pfa"].append(z)
                ps = []
                for k in ks:
                    l0, _, gu, sl = bkt[k]; m = mastery.get(k, l0); ps.append(m * (1 - sl) + (1 - m) * gu)
                rows["bkt"].append(logit(min(1 - 1e-6, max(1e-6, sum(ps) / len(ps)))))
                frac = [0.0] * len(STATES)
                for k in ks:
                    st = state.get(k, "unassessed")
                    if st == "demonstrated" and ts - last_ts[k] > 7 * 86400: st = "needs_review"
                    frac[STATES.index(st)] += 1 / len(ks)
                rows["edu"].append(frac)
            for q, y, ts in sitting:
                n_done += 1; n_right += y; asked.add(q)
                for t in Q[q][2]:
                    k = skills[t]; (s if y else f)[k] += 1
                    l0, tr, gu, sl = bkt[k]; m = mastery.get(k, l0); p = m * (1 - sl) + (1 - m) * gu
                    post = m * (1 - sl) / p if y else m * sl / (1 - p); mastery[k] = post + (1 - post) * tr
                    h = hist[k]; h.append({"obs_id": len(h), "outcome": "correct" if y else "incorrect", "assistance": "independent", "item_id": q, "observed_at": ts})
                    state[k] = derive_state(t, h)["state"]; last_ts[k] = ts      # the product's own rule
    return {k: np.array(v, dtype=float) for k, v in rows.items()}


def design(R, model):
    one = np.ones(len(R["y"])); d = R["d"]
    if model == "item_only": return np.c_[one, d]
    if model == "running_accuracy": return np.c_[one, d, R["acc"]]
    if model == "pfa": return np.c_[one, d, R["pfa"]]
    if model == "bkt": return np.c_[one, d, R["bkt"]]
    if model == "edumas": return np.c_[one, d, R["edu"][:, 1:]]
    if model == "edumas_states_only": return np.c_[one, R["edu"][:, 1:]]
    if model == "pfa_no_item": return np.c_[one, R["pfa"]]
    raise KeyError(model)


def irls(X, y, iters=30, ridge=1e-6):
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = sigmoid(X @ w); H = (X * (p * (1 - p))[:, None]).T @ X + ridge * np.eye(X.shape[1])
        step = np.linalg.solve(H, X.T @ (p - y) + ridge * w); w -= step
        if np.abs(step).max() < 1e-8: break
    return w


def auc(y, s):
    _, inv, cnt = np.unique(s, return_inverse=True, return_counts=True)
    rank = (np.cumsum(cnt) - (cnt - 1) / 2)[inv]; pos = y.sum(); neg = len(y) - pos
    return float((rank[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def losses(y, p): p = np.clip(p, 1e-7, 1 - 1e-7); return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def ece(y, p, bins=10):
    b = np.minimum((p * bins).astype(int), bins - 1)
    return float(sum(abs(y[b == i].mean() - p[b == i].mean()) * (b == i).mean() for i in range(bins) if (b == i).any()))


def metrics(y, p): return {"n": int(len(y)), "auc": round(auc(y, p), 4), "log_loss": round(float(losses(y, p).mean()), 4), "brier": round(float(((p - y) ** 2).mean()), 4), "ece": round(ece(y, p), 4)}


def student_bootstrap(users, y, pa, pb, n=2000, seed=26):
    """Mean log loss of a minus b, resampling whole students."""
    diff = losses(y, pa) - losses(y, pb); U = int(users.max()) + 1
    s = np.bincount(users.astype(int), weights=diff, minlength=U); c = np.bincount(users.astype(int), minlength=U)
    rnd = np.random.default_rng(seed); draws = []
    for _ in range(n):
        i = rnd.integers(0, U, U); draws.append(s[i].sum() / c[i].sum())
    return [round(float(diff.mean()), 5), round(float(np.quantile(draws, .025)), 5), round(float(np.quantile(draws, .975)), 5)]


MODELS = ("item_only", "running_accuracy", "pfa", "bkt", "edumas", "edumas_states_only", "pfa_no_item")


def main():
    t0 = time.time(); Q = questions(); data, skipped = load(Q); print("loaded", round(time.time() - t0), "s", flush=True)
    skills = {t: i for i, t in enumerate(sorted({t for _, _, tags in Q.values() for t in tags}))}
    diff, base_logit, base = item_difficulty(data["train"])
    pfa = fit_pfa(data["train"], Q, diff, base_logit, skills); print("pfa", round(time.time() - t0), "s", flush=True)
    bkt = fit_bkt(data["train"], Q, skills); print("bkt", round(time.time() - t0), "s", flush=True)
    dev = replay(data["dev"], Q, diff, base_logit, skills, pfa, bkt); test = replay(data["test"], Q, diff, base_logit, skills, pfa, bkt); print("replay", round(time.time() - t0), "s", flush=True)
    preds, weights = {}, {}
    for m in MODELS:
        w = irls(design(dev, m), dev["y"]); weights[m] = [round(float(x), 4) for x in w]; preds[m] = sigmoid(design(test, m) @ w)
    y = test["y"]; res = {m: metrics(y, preds[m]) for m in MODELS}
    groups = {"history_under_20": test["n"] < 20, "history_20_to_99": (test["n"] >= 20) & (test["n"] < 100), "history_100_plus": test["n"] >= 100, "first_exposure": test["rep"] == 0, "repeat_exposure": test["rep"] == 1}
    groups |= {f"part_{k}": test["part"] == k for k in range(1, 8)}
    sub = {g: {m: metrics(y[mask], preds[m][mask]) for m in ("item_only", "pfa", "bkt", "edumas")} for g, mask in groups.items() if mask.sum() > 500}
    state_table = {}
    for j, s in enumerate(STATES):
        mask = dev["edu"][:, j] == 1.0
        if mask.sum(): state_table[s] = {"dev_predictions_with_all_concepts_in_state": int(mask.sum()), "share_correct": round(float(dev["y"][mask].mean()), 3)}
    best_auc = max(res[m]["auc"] for m in ("item_only", "running_accuracy", "pfa", "bkt", "edumas"))
    d_pfa = student_bootstrap(test["u"], y, preds["edumas"], preds["pfa"])
    decision = {"edumas_auc_within_0.01_of_best": best_auc - res["edumas"]["auc"] <= 0.01, "log_loss_not_worse_than_pfa_by_more_than_0.005": res["edumas"]["log_loss"] - res["pfa"]["log_loss"] <= 0.005}
    decision["adequate_as_predictor"] = all(decision.values())
    out = {"students": N, "interaction_range_per_student": [MIN_LEN, MAX_LEN], "train_base_rate": round(base, 4), "skipped_rows": skipped, "concepts": len(skills),
           "predictions": {"dev": int(len(dev["y"])), "test": int(len(y))}, "test_base_rate": round(float(y.mean()), 4), "repeat_exposure_share": round(float(test["rep"].mean()), 4),
           "test": res, "primary_logloss_edumas_minus_pfa_mean_lo_hi": d_pfa, "logloss_edumas_minus_item_only": student_bootstrap(test["u"], y, preds["edumas"], preds["item_only"]),
           "decision": decision, "subgroups": sub, "edumas_state_calibration_on_dev": state_table, "dev_weights": weights,
           "data_sha256": {n: hashlib.sha256((D / n).read_bytes()).hexdigest() for n in ("EdNet-Contents.zip", "EdNet-KT1.zip")}, "wall_s": round(time.time() - t0)}
    OUT.mkdir(parents=True, exist_ok=True); (OUT / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("subgroups", "dev_weights")}, indent=1))


if __name__ == "__main__":
    if "--smoke" in sys.argv:
        N.update(train=300, dev=80, test=80); OUT = Path(sys.argv[sys.argv.index("--smoke") + 1])
    main()

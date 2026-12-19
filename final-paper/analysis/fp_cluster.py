import sys
sys.path.insert(0, sys.argv[1])
import numpy as np, pandas as pd
from scipy import stats
import analyze as A
for name, folder in A.MODELS.items():
    b, s = A.load(A.EXP / folder)
    s1 = s[(s.arm == 1) & (s.first_files != "control")].copy()
    s1["fp"] = s1.fp_locations.fillna("").map(lambda v: len(set(v.split())))
    s1["bug"] = s1.bug_ids.astype(str)
    p = s1[s1.n.isin([1, 34])].pivot_table(index=["bug", "seed"], columns="n", values="fp")
    miss = p[p.isna().any(axis=1)]
    p = p.dropna()
    d = (p[34] - p[1])
    print(f"\n{name}: pairs {len(p)}, dropped {list(miss.index)}")
    print(f"  review pairs: mean diff {d.mean():.3f}, Wilcoxon p {stats.wilcoxon(p[1], p[34]).pvalue:.3g}")
    pb = p.groupby(level="bug").mean()
    db = pb[34] - pb[1]
    up, down = int((db > 0).sum()), int((db < 0).sum())
    print(f"  bug level (25 bugs, seed means): mean diff {db.mean():.3f}, Wilcoxon p {stats.wilcoxon(pb[1], pb[34]).pvalue:.3g}, "
          f"bugs higher/lower/tied {up}/{down}/{len(db)-up-down}, sign p {stats.binomtest(up, up+down).pvalue:.3g}")
    rng = np.random.default_rng(0); bugs = db.index.values
    # cluster bootstrap over bugs of the pooled per-review means at each end
    g1 = s1[s1.n == 1].groupby("bug").fp.agg(["sum", "count"]); g34 = s1[s1.n == 34].groupby("bug").fp.agg(["sum", "count"])
    bs = []
    for _ in range(10000):
        k = rng.choice(bugs, len(bugs))
        bs.append(g34.loc[k, "sum"].sum() / g34.loc[k, "count"].sum() - g1.loc[k, "sum"].sum() / g1.loc[k, "count"].sum())
    print(f"  pooled means {g1['sum'].sum()/g1['count'].sum():.2f} -> {g34['sum'].sum()/g34['count'].sum():.2f}, "
          f"cluster-bootstrap 95% CI of change [{np.percentile(bs,2.5):.2f}, {np.percentile(bs,97.5):.2f}]")
    # F6: one-review distinct FPs
    for arm, lab in ((2, "prompt"), (3, "agent")):
        sx = s[s.arm == arm].copy()
        sx["f"] = sx.fp_locations.fillna("").map(lambda v: set(v.split()))
        pooled = sx.groupby("n").f.apply(lambda c: len(set().union(*c))).sum()
        per = sx.assign(k=sx.f.map(len)).groupby("seed").k.sum()
        print(f"  {lab}: three pooled {pooled} distinct FPs over six sizes; one review (summed over sizes, per seed) {dict(per)} mean {per.mean():.1f}; reviews {len(sx)}")

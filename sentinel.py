#!/usr/bin/env python3
"""WeightCopy Sentinel: forensics for Bittensor subnet weight matrices.

Detects, from epoch snapshots of validator->miner weights:
 1. median-matching copiers (hugging the stake-weighted median)
 2. stake-weighted-mean copiers (the historical averaging attack)
 3. lag-k copiers (validator t ~= consensus t-k, k=1..3; commit-reveal
    reveal periods can span several tempos)
 4. partial copiers (copy only the consensus top-k proportions)
 5. sybil miner clusters (near-identical miner support vectors)
 6. cartel excess (validator overweighting vs consensus)
All copier signals are subnet-relative (judged vs this subnet's own
dispersion) so honest same-template convergence is not flagged.
Pure stdlib. Input JSON: {"epochs":[{"epoch":int,"stake":{v:s},
 "weights":{v:{m:w}}}]}
"""
import html, json, math, sys, random, statistics
from collections import defaultdict

def norm(v):
    s=sum(v.values()) or 1.0
    return {k:x/s for k,x in v.items()}

def cosine(a,b):
    ks=set(a)|set(b)
    d=sum(a.get(k,0)*b.get(k,0) for k in ks)
    na=math.sqrt(sum(x*x for x in a.values())); nb=math.sqrt(sum(x*x for x in b.values()))
    return d/(na*nb) if na and nb else 0.0

def l1(a,b):
    return sum(abs(a.get(k,0)-b.get(k,0)) for k in set(a)|set(b))

def weighted_mean(weights, stake, exclude=None):
    """Stake-weighted mean weight vector (leave-one-out if exclude set):
    the target of the historical stake-weighted averaging attack."""
    miners=set()
    for v,w in weights.items():
        if v!=exclude: miners|=set(w)
    tot=sum(stake.get(v,0) for v in weights if v!=exclude) or 1.0
    return norm({m:sum(stake.get(v,0)*norm(w).get(m,0)
                        for v,w in weights.items() if v!=exclude)/tot
                 for m in miners})

def topk_l1(w, cons, k=5):
    """L1 between w and consensus restricted to consensus top-k miners,
    each renormalized inside the top-k: catches partial copiers who copy
    only the head of the distribution and improvise the tail."""
    top=sorted(cons, key=lambda m:-cons[m])[:k]
    if not top: return 0.0
    return l1(norm({m:w.get(m,0) for m in top}),
              norm({m:cons[m] for m in top}))

def quantize_u16(w):
    """Round weights to on-chain u16 granularity (1/65535)."""
    return norm({m:round(x*65535)/65535 for m,x in w.items()})

def clean_epoch(e):
    """Chain-detail alignment: drop inactive validators (zero stake or
    all-zero weights) and remove self-weights (validator id == miner id)
    before any consensus math, mirroring on-chain weight processing."""
    weights={}
    for v,w in e["weights"].items():
        if e["stake"].get(v,0)<=0: continue
        ww={m:x for m,x in w.items() if m!=v and x>0}
        if ww: weights[v]=norm(ww)
    return {"epoch":e["epoch"],
            "stake":{v:e["stake"][v] for v in weights},
            "weights":weights}

def consensus(weights, stake, kappa=0.5):
    """Stake-weighted median per miner (Yuma consensus weight)."""
    miners=set()
    for w in weights.values(): miners|=set(w)
    total=sum(stake.values()) or 1.0
    out={}
    for m in miners:
        pairs=sorted(((w.get(m,0.0), stake.get(v,0)/total) for v,w in weights.items()),
                     key=lambda p:-p[0])
        cum=0.0; val=0.0
        for w,s in pairs:
            cum+=s; val=w
            if cum>=kappa: break
        out[m]=val
    return norm(out)

def validate(data):
    if not isinstance(data,dict) or not isinstance(data.get("epochs"),list) or not data["epochs"]:
        raise ValueError('input must be {"epochs":[{...}, ...]} with >=1 epoch')
    for e in data["epochs"]:
        if not isinstance(e,dict) or "epoch" not in e or not isinstance(e.get("stake"),dict)            or not isinstance(e.get("weights"),dict) or not e["weights"]:
            raise ValueError("each epoch needs epoch, stake{validator:stake}, weights{validator:{miner:weight}}")
        for v,w in e["weights"].items():
            if not isinstance(w,dict) or not w or any(not isinstance(x,(int,float)) or x<0 for x in w.values()):
                raise ValueError(f"weights[{v}] must be {{miner: non-negative number}}")
    return data


def binom_sf(k,n,p=0.5):
    """P(X>=k) for Binomial(n,p): temporal-evidence significance.
    Partner synthesis round-2: WorkBuddy's lag-advantage + FDR design,
    validated 2026-12-23 (bench50 lag FP 2/1200, stress lag FP 0/1200)."""
    if n==0 or k<=0: return 1.0
    return min(1.0,sum(math.comb(n,i)*p**i*(1-p)**(n-i) for i in range(k,n+1)))

def bh_fdr(pvals):
    """Benjamini-Hochberg q-values, input/output dict validator->value."""
    items=sorted(pvals.items(), key=lambda kv:kv[1]); m=len(items); out={}; prev=1.0
    for rank,(v,pv) in enumerate(reversed(items),1):
        i=m-rank+1; prev=min(prev,pv*m/i); out[v]=min(1.0,prev)
    return out

def temporal_evidence(epochs, cons):
    """Per-validator temporal evidence (ChatGPT LOO lag-vs-current idea,
    simplified to consensus targets + WorkBuddy drift gate/FDR):
    an epoch is informative only if consensus actually moved
    (drift=1-cos(cons_t,cons_t-1)>0.02); a lag win is cos(w,cons_t-1)
    exceeding cos(w,cons_t) by >0.02. Static honest convergence cannot
    win because drift~0 epochs are excluded. Returns dict v->stats
    with binomial p and BH-FDR q across validators."""
    stats={}
    validators=sorted({v for e in epochs for v in e["weights"]})
    for v in validators:
        wins=0; informative=0; adv=[]
        for i in range(1,len(epochs)):
            if v not in epochs[i]["weights"]: continue
            drift=1-cosine(cons[i],cons[i-1])
            if drift<=0.02: continue
            informative+=1
            w=epochs[i]["weights"][v]
            a=cosine(w,cons[i-1])-cosine(w,cons[i]); adv.append(a)
            if a>0.02: wins+=1
        stats[v]={"informative_epochs":informative,"lag_wins":wins,
                  "mean_lag_advantage":round(sum(adv)/len(adv),4) if adv else 0.0,
                  "p_value":round(binom_sf(wins,informative),6)}
    q=bh_fdr({v:x["p_value"] for v,x in stats.items()})
    for v in stats: stats[v]["q_value_fdr"]=round(q[v],6)
    return stats

def evidence_grade(flagged, score, persistence, n, temporal):
    """Graded verdict ladder (Grok round-2 idea, calibrated to the
    validated subnet-relative signals instead of Grok's uncalibrated
    lag_advantage>0.05 hard gate, which measured detection 23/120 and
    failed 3/10 of its own tests on 2026-12-23). CLEAR/WATCH/SUSPECT/
    HIGH-CONFIDENCE is a statistical-evidence grade, never proof of
    copying; top grade needs persistence plus either temporal
    corroboration (FDR q<0.05) or an extreme static pattern."""
    if not flagged: return "CLEAR"
    q=(temporal or {}).get("q_value_fdr",1.0)
    if n>=8 and persistence>=0.5 and score>=0.75 and \
       (q<0.05 or (score>=0.9 and persistence>=0.8)):
        return "HIGH-CONFIDENCE"
    if score>=0.5 or persistence>=0.5 or q<0.05: return "SUSPECT"
    return "WATCH"

def analyze(data, sybil_cosine=0.999, sybil_rel_tol=0.01, topk=5, max_lag=3):
    validate(data)
    epochs=[clean_epoch(e) for e in sorted(data["epochs"], key=lambda e:e["epoch"])]
    epochs=[e for e in epochs if e["weights"]]
    if not epochs: raise ValueError("no active validators (stake>0 with weights)")
    cons=[consensus(e["weights"], e["stake"]) for e in epochs]
    temporal=temporal_evidence(epochs,cons)
    # epoch stake-weighted mean totals; leave-one-out mean per validator
    # is then O(miners), not O(validators x miners) per validator
    mean_tot=[]
    for e in epochs:
        tot=sum(e["stake"].values()) or 1.0
        ms={m for w in e["weights"].values() for m in w}
        mean_tot.append((tot,{m:sum(e["stake"][v]*w.get(m,0)
                                     for v,w in e["weights"].items()) for m in ms}))
    validators=sorted({v for e in epochs for v in e["weights"]})
    miners=sorted({m for e in epochs for w in e["weights"].values() for m in w})
    # Subnet-relative baselines (negative-control calibration): honest
    # validators sharing a template/judge legitimately converge, so an
    # absolute closeness threshold false-positives on whole subnets.
    # Flag only outliers vs this subnet's own dispersion. Partner review
    # 2026-12-21 (WorkBuddy + ChatGPT) both flagged this failure mode;
    # same-template honest control: old rule flagged 240/240 at sigma
    # 0.15, relative rule 0/240, synthetic copier recall unchanged.
    # Round-2 signals (mean / lag-k / partial) use the same relative
    # gate; calibrated 2026-12-23: injected attackers' distance ratios
    # <=0.46 vs subnet median, honest extremes >=0.79, gate at 0.60.
    raw={}
    for v in validators:
        d_med=[]; d_mean=[]; d_part=[]; lags={k:[] for k in range(1,max_lag+1)}
        for i,e in enumerate(epochs):
            if v not in e["weights"]: continue
            w=e["weights"][v]
            d_med.append(l1(w, cons[i]))
            tot,mtot=mean_tot[i]; sv=e["stake"][v]
            loo=norm({m:(mtot[m]-sv*w.get(m,0))/max(tot-sv,1e-12) for m in mtot}) \
                if tot>sv else cons[i]
            d_mean.append(l1(w, loo))
            d_part.append(topk_l1(w, cons[i], topk))
            for k in lags:
                if i>=k: lags[k].append(cosine(w, cons[i-k]))
        raw[v]={"med":d_med,"mean":d_mean,"part":d_part,"lags":lags}
    def base(key):
        vals=[sum(r[key])/len(r[key]) for r in raw.values() if r[key]]
        return statistics.median(vals) if vals else 0.0
    base_dm, base_dmean, base_dpart = base("med") or 1.0, base("mean") or 1.0, base("part") or 1.0
    base_lag={}
    for k in range(1,max_lag+1):
        vals=[sum(r["lags"][k])/len(r["lags"][k]) for r in raw.values() if r["lags"][k]]
        base_lag[k]=statistics.median(vals) if vals else 0.0
    def ratio_signal(r):  # 0 at ratio>=0.6, ->1 as ratio->0
        return max(0.0,(0.6-r)/0.6)
    vreport={}
    for v in validators:
        r=raw[v]
        def avg(xs): return sum(xs)/len(xs) if xs else 0.0
        dm, dmean, dpart = avg(r["med"]), avg(r["mean"]), avg(r["part"])
        ratio, ratio_mean, ratio_part = dm/base_dm, dmean/base_dmean, dpart/base_dpart
        lag_cos={k:avg(r["lags"][k]) for k in r["lags"]}
        lag_excess={k:lag_cos[k]-base_lag[k] for k in lag_cos}
        best_lag=max(lag_excess, key=lambda k:lag_excess[k]) if lag_excess else 1
        lg, lg_ex = lag_cos.get(1,0.0), lag_excess.get(1,0.0)
        lag_term=max((0.4*min(1.0,lag_excess[k]/0.03) if lag_cos[k]>0.96 else 0.0)
                     for k in lag_cos) if lag_cos else 0.0
        signals={"median":round(ratio_signal(ratio)*0.6+lag_term,4),
                 "weighted_mean":round(ratio_signal(ratio_mean)*0.9,4),
                 "partial_topk":round(ratio_signal(ratio_part)*0.9,4),
                 "lag":round(ratio_signal(ratio)*0.6+lag_term,4)}
        score=min(1.0, max(signals.values()))
        dominant=max(signals, key=lambda s:signals[s])
        flagged_epochs=sum(1 for d in r["med"] if d/base_dm<0.45)
        n=len(r["med"])
        flagged=score>=0.35
        vreport[v]={"median_l1":round(dm,4),"lag_cosine":round(lg,4),
                    "closeness_ratio_vs_subnet":round(ratio,4),
                    "mean_closeness_ratio_vs_subnet":round(ratio_mean,4),
                    "partial_topk_ratio_vs_subnet":round(ratio_part,4),
                    "lag_excess_vs_subnet":round(lg_ex,4),
                    "best_lag_epochs":best_lag,
                    "lag_excess_by_k":{str(k):round(x,4) for k,x in lag_excess.items()},
                    "signal_scores":signals,"dominant_signal":dominant,
                    "copier_score":round(score,4),
                    "flagged": flagged,
                    "verdict":evidence_grade(flagged,score,
                        round(flagged_epochs/n,3) if n else 0,n,temporal.get(v,{})),
                    "evidence_tier":("high-confidence investigation" if flagged and n>=8 else
                                     "warning" if flagged else "observe"),
                    "alternative_explanations":["shared template/judge/data source",
                        "consensus convergence rewarded by Yuma","legitimate lagged re-evaluation"],
                    "epochs_observed":n,
                    "median_hugging_epochs":flagged_epochs,
                    "persistence":round(flagged_epochs/n,3) if n else 0,
                    "temporal_evidence":temporal.get(v,{}),
                    "confidence":"low" if n<3 else ("medium" if n<8 else "high")}
    # sybil miner clusters: support vector across validators (avg epoch)
    support={m:{} for m in miners}
    for e in epochs:
        for v,w in e["weights"].items():
            for m,x in w.items():
                support[m][v]=support[m].get(v,0)+x/len(epochs)
    clusters=[]; used=set()
    for i,a in enumerate(miners):
        if a in used: continue
        grp=[a]
        for b in miners[i+1:]:
            ta,tb=sum(support[a].values()),sum(support[b].values())
            # relative (not absolute) support tolerance: an absolute 0.02
            # window false-positived on high-support honest pairs in eval
            if cosine(support[a],support[b])>sybil_cosine and \
               abs(ta-tb)<=sybil_rel_tol*max(ta,tb,1e-12):
                grp.append(b)
        if len(grp)>1:
            clusters.append(grp); used|=set(grp)
    cluster_evidence=[]
    for grp in clusters:
        cosines=[cosine(support[a],support[b]) for i,a in enumerate(grp) for b in grp[i+1:]]
        cluster_evidence.append({"members":grp,
            "min_pair_cosine":round(min(cosines),6) if cosines else 1.0,
            "mean_support_total":round(sum(sum(support[m].values()) for m in grp)/len(grp),4),
            "note":"investigation lead, not proof of common control"})
    # cartel excess: top validator bloc by shared overweight vs consensus
    excess=defaultdict(float)
    for i,e in enumerate(epochs):
        for v,w in e["weights"].items():
            wn=norm(w)
            ex=sum(max(0.0, wn.get(m,0)-cons[i].get(m,0)) for m in miners)
            excess[v]+=ex/len(epochs)
    cartel=sorted(excess.items(), key=lambda p:-p[1])[:3]
    return {"summary":{"flagged_validators":sorted(v for v,x in vreport.items() if x["flagged"]),
                       "sybil_cluster_count":len(clusters),"epochs":len(epochs),
                       "subnet_baseline_median_l1":round(base_dm,4),
                       "subnet_baseline_lag_cosine":round(base_lag.get(1,0.0),4),
                       "subnet_baseline_mean_l1":round(base_dmean,4),
                       "subnet_baseline_partial_topk_l1":round(base_dpart,4),
                       "note":"audit evidence, not proof of copying; similarity alone never establishes copying"},
            "validators":vreport,"sybil_clusters":clusters,
            "sybil_cluster_evidence":cluster_evidence,
            "top_excess_validators":[{"validator":v,"mean_excess":round(x,4)} for v,x in cartel],
            "epochs":len(epochs)}

def synth(seed=42, n_val=12, n_min=20, n_ep=15, n_copier=3, n_sybil=4):
    """Synthetic ground truth: honest noisy validators, median copiers,
    lag copier, sybil miner clones of miner0."""
    rng=random.Random(seed)
    quality={f"m{j}":rng.random()**2 for j in range(n_min)}
    stake={f"v{i}":rng.random()+0.2 for i in range(n_val)}
    epochs=[]; prev_cons=None
    for ep in range(n_ep):
        weights={}
        honest={}
        for i in range(n_val-n_copier):
            v=f"v{i}"
            honest[v]=norm({m:max(0.001,q*rng.lognormvariate(0,0.45)) for m,q in quality.items()})
        cons=consensus(honest, {v:stake[v] for v in honest})
        weights.update(honest)
        for c in range(n_copier):
            v=f"v{n_val-n_copier+c}"
            base=prev_cons if (c==0 and prev_cons) else cons  # v9 = lag copier
            weights[v]=norm({m:max(0.0005,x*rng.lognormvariate(0,0.03)) for m,x in base.items()})
        # sybil clones: split miner0 support pattern onto clone ids
        for v in weights:
            share=weights[v].get("m0",0)
            for s in range(n_sybil):
                weights[v][f"sybil{s}"]=share/(n_sybil+1)
            weights[v]["m0"]=share/(n_sybil+1)
            weights[v]=norm(weights[v])
        epochs.append({"epoch":ep,"stake":stake,"weights":weights})
        prev_cons=consensus(weights, stake)
    truth={"copiers":[f"v{n_val-n_copier+c}" for c in range(n_copier)],
           "sybil":["m0"]+[f"sybil{s}" for s in range(n_sybil)]}
    return {"epochs":epochs}, truth

def evaluate(seed=42):
    data,truth=synth(seed)
    r=analyze(data)
    flagged={v for v,x in r["validators"].items() if x["flagged"]}
    tp=len(flagged & set(truth["copiers"]))
    prec=tp/len(flagged) if flagged else 0; rec=tp/len(truth["copiers"])
    syb_found=any(set(truth["sybil"])<=set(c) for c in r["sybil_clusters"])
    return {"seed":seed,"flagged":sorted(flagged),"truth_copiers":truth["copiers"],
            "precision":round(prec,3),"recall":round(rec,3),
            "sybil_cluster_found":syb_found,"clusters":r["sybil_clusters"]}

def evaluate_many(n=50):
    rs=[evaluate(s) for s in range(n)]
    return {"seeds":n,
            "precision_mean":round(sum(r["precision"] for r in rs)/n,4),
            "recall_mean":round(sum(r["recall"] for r in rs)/n,4),
            "sybil_found":f"{sum(r['sybil_cluster_found'] for r in rs)}/{n}",
            "extra_clusters_total":sum(max(0,len(r["clusters"])-1) for r in rs)}

def evaluate_negative_control(n=20, sigma=0.15):
    """All-honest same-template subnet: flags here are false positives.
    The decisive control partner review asked for before any detector."""
    flags=0; total=0
    for seed in range(n):
        rng=random.Random(1000+seed)
        quality={f"m{j}":rng.random()**2 for j in range(20)}
        stake={f"v{i}":rng.random()+0.2 for i in range(12)}
        epochs=[]
        for ep in range(15):
            weights={f"v{i}":norm({m:max(0.001,q*rng.lognormvariate(0,sigma))
                                   for m,q in quality.items()}) for i in range(12)}
            epochs.append({"epoch":ep,"stake":stake,"weights":weights})
        flags+=len(analyze({"epochs":epochs})["summary"]["flagged_validators"]); total+=12
    return {"seeds":n,"sigma":sigma,"false_flags":flags,"validators":total}


def evaluate_temporal_stress(n=20, sigma=0.08):
    """Shared-template stress negative control (WorkBuddy round-2):
    all-honest validators on one template with drifting quality.
    Temporal q<0.05 flags here are false positives; static closeness
    would flag most of the subnet, temporal evidence should not."""
    flags=0; total=0
    for seed in range(n):
        rng=random.Random(2000+seed)
        quality={f"m{j}":rng.random()**2 for j in range(20)}
        stake={f"v{i}":rng.random()+0.2 for i in range(12)}
        epochs=[]
        for ep in range(15):
            quality={m:max(0.001,q*rng.lognormvariate(0,0.25)) for m,q in quality.items()}
            weights={f"v{i}":norm({m:max(0.001,q*rng.lognormvariate(0,sigma))
                                   for m,q in quality.items()}) for i in range(12)}
            epochs.append({"epoch":ep,"stake":stake,"weights":weights})
        r=analyze({"epochs":epochs})
        flags+=sum(1 for x in r["validators"].values()
                   if x["temporal_evidence"].get("q_value_fdr",1)<0.05)
        total+=12
    return {"seeds":n,"sigma":sigma,"temporal_false_flags_q05":flags,"validators":total}

ATTACK_KINDS=("median","weighted_mean","lag2","lag3","partial","noisy_median")
def synth_attack(seed=42, kind="weighted_mean", n_val=12, n_min=20, n_ep=15):
    """One injected attacker of `kind` among honest validators."""
    rng=random.Random(seed)
    quality={f"m{j}":rng.random()**2 for j in range(n_min)}
    stake={f"v{i}":rng.random()+0.2 for i in range(n_val)}
    epochs=[]; hist=[]
    for ep in range(n_ep):
        honest={f"v{i}":norm({m:max(0.001,q*rng.lognormvariate(0,0.45))
                              for m,q in quality.items()}) for i in range(n_val-1)}
        hs={v:stake[v] for v in honest}
        cons=consensus(honest,hs)
        if kind=="weighted_mean": base=weighted_mean(honest,hs)
        elif kind in ("lag2","lag3"):
            k=int(kind[-1]); base=hist[-k] if len(hist)>=k else cons
        elif kind=="partial":
            top=sorted(cons,key=lambda m:-cons[m])[:5]; tm=sum(cons[m] for m in top)
            rest=norm({m:max(0.001,quality[m]*rng.lognormvariate(0,0.45))
                       for m in quality if m not in top})
            base={m:0.8*cons[m]/tm for m in top}
            base.update({m:0.2*x for m,x in rest.items()})
        else: base=cons
        sig=0.10 if kind=="noisy_median" else 0.03
        atk=norm({m:max(0.0005,x*rng.lognormvariate(0,sig)) for m,x in base.items()})
        weights=dict(honest,atk=atk)
        epochs.append({"epoch":ep,"stake":dict(stake,atk=0.5),"weights":weights})
        hist.append(cons)
    return {"epochs":epochs}

def evaluate_attacks(n=20):
    """Attack matrix: per-kind attacker recall + honest false flags."""
    out={}
    for kind in ATTACK_KINDS:
        caught=0; false_flags=0
        for seed in range(n):
            r=analyze(synth_attack(seed,kind))
            flagged=set(r["summary"]["flagged_validators"])
            caught+= "atk" in flagged
            false_flags+=len(flagged-{"atk"})
        out[kind]={"seeds":n,"attacker_caught":f"{caught}/{n}",
                   "honest_false_flags":false_flags}
    return out

def convert_metagraph(data, epoch=0):
    """Exporter: metagraph-style export -> sentinel snapshot format.
    Accepts {"stake":[s..],"weights":[[w..]..]} (uid-indexed matrix,
    u16 values >1 are scaled by 1/65535) or
    {"validators":[{"uid":..,"stake":..,"weights":{miner_uid:w}}]}.
    No chain connection, no keys: file-in, file-out."""
    epochs_in=data.get("epochs") if isinstance(data,dict) else None
    if epochs_in:
        return {"epochs":[convert_metagraph(e,e.get("epoch",i))["epochs"][0]
                           for i,e in enumerate(epochs_in)]}
    stake={}; weights={}
    if isinstance(data.get("validators"),list):
        for val in data["validators"]:
            v=str(val.get("uid",val.get("hotkey","?")))
            stake[v]=float(val.get("stake",0))
            weights[v]={str(m):(x/65535 if x>1 else x)
                        for m,x in val.get("weights",{}).items() if x}
    elif isinstance(data.get("weights"),list):
        stakes=data.get("stake",[])
        for i,row in enumerate(data["weights"]):
            v=str(i); stake[v]=float(stakes[i]) if i<len(stakes) else 0.0
            weights[v]={str(j):(x/65535 if x>1 else x)
                        for j,x in enumerate(row) if x}
    else:
        raise ValueError("unrecognized metagraph export shape")
    weights={v:w for v,w in weights.items() if w}
    return {"epochs":[{"epoch":epoch,"stake":stake,"weights":weights}]}

def render_html(report):
    """Single-file HTML evidence report for non-technical subnet owners.
    Zero dependencies, no external assets, all values escaped."""
    s=report["summary"]; rows=[]
    for v,x in sorted(report["validators"].items(),
                      key=lambda kv:-kv[1]["copier_score"]):
        pct=int(x["copier_score"]*100)
        color="#c0392b" if x["flagged"] else "#27ae60"
        rows.append(
          f"<tr><td>{html.escape(v)}</td>"
          f"<td><div style='background:#eee;width:160px'>"
          f"<div style='background:{color};width:{pct}%;height:14px'></div></div></td>"
          f"<td>{x['copier_score']:.2f}</td><td>{html.escape(x['dominant_signal'])}</td>"
          f"<td>{html.escape(x.get('verdict',x['evidence_tier']))}</td>"
          f"<td>{x['epochs_observed']}</td><td>{x['confidence']}</td></tr>")
    clusters="".join(
        f"<li>{html.escape(', '.join(c))} "
        f"(min pair cosine {e['min_pair_cosine']})</li>"
        for c,e in zip(report["sybil_clusters"],report["sybil_cluster_evidence"]))
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>WeightCopy Sentinel report</title>
<style>body{{font-family:system-ui,sans-serif;margin:2em;color:#222}}
table{{border-collapse:collapse}}td,th{{padding:6px 10px;border-bottom:1px solid #ddd}}
.flag{{color:#c0392b;font-weight:bold}}</style></head><body>
<h1>WeightCopy Sentinel — audit report</h1>
<p>Epochs analyzed: {s['epochs']} · Flagged validators:
<span class="flag">{html.escape(', '.join(s['flagged_validators']) or 'none')}</span>
· Sybil clusters: {s['sybil_cluster_count']}</p>
<table><tr><th>Validator</th><th>Copier score</th><th></th><th>Dominant signal</th>
<th>Evidence tier</th><th>Epochs</th><th>Confidence</th></tr>{''.join(rows)}</table>
<h2>Sybil miner clusters (investigation leads)</h2><ul>{clusters or '<li>none</li>'}</ul>
<p><em>{html.escape(s['note'])}. Alternative explanations per validator are in the JSON report.</em></p>
</body></html>"""


if __name__=="__main__":
    if len(sys.argv)>2 and sys.argv[1]=="eval" and sys.argv[2]=="summary":
        print(json.dumps(evaluate_many(int(sys.argv[3]) if len(sys.argv)>3 else 50),indent=2))
    elif len(sys.argv)>1 and sys.argv[1]=="eval":
        seeds=[int(x) for x in sys.argv[2:]] or [42,1,2,3,4]
        for s in seeds: print(json.dumps(evaluate(s)))
    elif len(sys.argv)>1 and sys.argv[1]=="stress":
        print(json.dumps(evaluate_temporal_stress(int(sys.argv[2]) if len(sys.argv)>2 else 20),indent=2))
    elif len(sys.argv)>2 and sys.argv[1]=="attacks":
        print(json.dumps(evaluate_attacks(int(sys.argv[2])),indent=2))
    elif len(sys.argv)>3 and sys.argv[1]=="convert":
        json.dump(convert_metagraph(json.load(open(sys.argv[2]))),
                  open(sys.argv[3],"w"),indent=2); print("wrote",sys.argv[3])
    elif len(sys.argv)>3 and sys.argv[1]=="--html":
        open(sys.argv[3],"w").write(render_html(analyze(json.load(open(sys.argv[2])))))
        print("wrote",sys.argv[3])
    elif len(sys.argv)>1:
        print(json.dumps(analyze(json.load(open(sys.argv[1]))),indent=2))
    else:
        data,_=synth(); print(json.dumps(analyze(data),indent=2))

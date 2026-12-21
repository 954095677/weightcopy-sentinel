#!/usr/bin/env python3
"""WeightCopy Sentinel: forensics for Bittensor subnet weight matrices.

Detects, from epoch snapshots of validator->miner weights:
 1. median-matching weight copiers (validators hugging stake-weighted median)
 2. lag copiers (validator t ~= consensus t-1)
 3. sybil miner clusters (near-identical miner support vectors)
 4. cartel excess (validator bloc overweighting a miner set vs consensus)
Pure stdlib. Input JSON: {"epochs":[{"epoch":int,"stake":{v:s},
 "weights":{v:{m:w}}}]}
"""
import json, math, sys, random, statistics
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

def analyze(data, sybil_cosine=0.999, sybil_rel_tol=0.01):
    validate(data)
    epochs=sorted(data["epochs"], key=lambda e:e["epoch"])
    cons=[consensus(e["weights"], e["stake"]) for e in epochs]
    validators=sorted({v for e in epochs for v in e["weights"]})
    miners=sorted({m for e in epochs for w in e["weights"].values() for m in w})
    # Subnet-relative baselines (negative-control calibration): honest
    # validators sharing a template/judge legitimately converge, so an
    # absolute closeness threshold false-positives on whole subnets.
    # Flag only outliers vs this subnet's own dispersion. Partner review
    # 2026-12-21 (WorkBuddy + ChatGPT) both flagged this failure mode;
    # same-template honest control: old rule flagged 240/240 at sigma
    # 0.15, relative rule 0/240, synthetic copier recall unchanged.
    raw={}
    for v in validators:
        d_med=[]; lag=[]
        for i,e in enumerate(epochs):
            if v not in e["weights"]: continue
            w=norm(e["weights"][v])
            d_med.append(l1(w, cons[i]))
            if i>0: lag.append(cosine(w, cons[i-1]))
        raw[v]=(d_med,lag)
    base_dm=statistics.median(sum(d)/len(d) for d,_ in raw.values() if d) or 1.0
    base_lg=statistics.median(sum(l)/len(l) for _,l in raw.values() if l) if any(l for _,l in raw.values()) else 0.0
    vreport={}
    for v in validators:
        d_med,lag=raw[v]
        dm=sum(d_med)/len(d_med) if d_med else 9
        lg=sum(lag)/len(lag) if lag else 0
        ratio=dm/base_dm if base_dm else 1.0
        lag_excess=lg-base_lg
        score=max(0.0,(0.6-ratio)/0.6)*0.6 + (max(0.0,min(1.0,lag_excess/0.03))*0.4 if lg>0.96 else 0.0)
        flagged_epochs=sum(1 for d in d_med if d/base_dm<0.45)
        n=len(d_med)
        flagged=score>=0.35
        vreport[v]={"median_l1":round(dm,4),"lag_cosine":round(lg,4),
                    "closeness_ratio_vs_subnet":round(ratio,4),
                    "lag_excess_vs_subnet":round(lag_excess,4),
                    "copier_score":round(min(score,1.0),4),
                    "flagged": flagged,
                    "evidence_tier":("high-confidence investigation" if flagged and n>=8 else
                                     "warning" if flagged else "observe"),
                    "alternative_explanations":["shared template/judge/data source",
                        "consensus convergence rewarded by Yuma","legitimate lagged re-evaluation"],
                    "epochs_observed":n,
                    "median_hugging_epochs":flagged_epochs,
                    "persistence":round(flagged_epochs/n,3) if n else 0,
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
                       "subnet_baseline_lag_cosine":round(base_lg,4),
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

if __name__=="__main__":
    if len(sys.argv)>2 and sys.argv[1]=="eval" and sys.argv[2]=="summary":
        print(json.dumps(evaluate_many(int(sys.argv[3]) if len(sys.argv)>3 else 50),indent=2))
    elif len(sys.argv)>1 and sys.argv[1]=="eval":
        seeds=[int(x) for x in sys.argv[2:]] or [42,1,2,3,4]
        for s in seeds: print(json.dumps(evaluate(s)))
    elif len(sys.argv)>1:
        print(json.dumps(analyze(json.load(open(sys.argv[1]))),indent=2))
    else:
        data,_=synth(); print(json.dumps(analyze(data),indent=2))

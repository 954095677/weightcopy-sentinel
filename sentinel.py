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
import json, math, sys, random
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

def analyze(data):
    epochs=sorted(data["epochs"], key=lambda e:e["epoch"])
    cons=[consensus(e["weights"], e["stake"]) for e in epochs]
    validators=sorted({v for e in epochs for v in e["weights"]})
    miners=sorted({m for e in epochs for w in e["weights"].values() for m in w})
    vreport={}
    for v in validators:
        d_med=[]; lag=[]
        for i,e in enumerate(epochs):
            if v not in e["weights"]: continue
            w=norm(e["weights"][v])
            d_med.append(l1(w, cons[i]))
            if i>0: lag.append(cosine(w, cons[i-1]))
        dm=sum(d_med)/len(d_med) if d_med else 9
        lg=sum(lag)/len(lag) if lag else 0
        # copier score: suspiciously close to median AND/OR tracks lagged consensus
        score=max(0.0, 1-dm/0.35)*0.6 + max(0.0,(lg-0.90)/0.10)*0.4
        vreport[v]={"median_l1":round(dm,4),"lag_cosine":round(lg,4),
                    "copier_score":round(min(score,1.0),4),
                    "flagged": score>=0.55}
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
            if cosine(support[a],support[b])>0.995 and \
               abs(sum(support[a].values())-sum(support[b].values()))<0.02:
                grp.append(b)
        if len(grp)>1:
            clusters.append(grp); used|=set(grp)
    # cartel excess: top validator bloc by shared overweight vs consensus
    excess=defaultdict(float)
    for i,e in enumerate(epochs):
        for v,w in e["weights"].items():
            wn=norm(w)
            ex=sum(max(0.0, wn.get(m,0)-cons[i].get(m,0)) for m in miners)
            excess[v]+=ex/len(epochs)
    cartel=sorted(excess.items(), key=lambda p:-p[1])[:3]
    return {"validators":vreport,"sybil_clusters":clusters,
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

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="eval":
        seeds=[int(x) for x in sys.argv[2:]] or [42,1,2,3,4]
        for s in seeds: print(json.dumps(evaluate(s)))
    elif len(sys.argv)>1:
        print(json.dumps(analyze(json.load(open(sys.argv[1]))),indent=2))
    else:
        data,_=synth(); print(json.dumps(analyze(data),indent=2))

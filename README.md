# WeightCopy Sentinel — Bittensor Track 2 (Tools)

Forensics for subnet weight matrices: detect median-matching and lag
weight-copying validators, sybil miner clusters, and cartel excess from
epoch snapshots. Unlike a simulator, it audits weights that already exist
(on-chain exports or local logs) and reports evidence per validator.

## Run
```bash
python3 sentinel.py            # demo on synthetic ground truth
python3 sentinel.py eval 42 1 2 3   # precision/recall vs injected truth
python3 sentinel.py eval summary 50  # aggregate over 50 seeds
python3 sentinel.py snapshots.json  # analyze real export
python3 -m pytest tests/ -q   # or: python3 tests/test_sentinel.py
```
Input JSON: `{"epochs":[{"epoch":0,"stake":{"v0":1.0},"weights":{"v0":{"m0":0.5}}}]}`

## Method
- Yuma consensus weight = stake-weighted median (kappa=0.5) per miner.
- Copier score is subnet-relative: L1 distance to the median and lag
  cosine are judged against this subnet's own median dispersion, not an
  absolute threshold. Honest validators sharing a template/judge
  legitimately converge (Yuma rewards it); an absolute rule flagged
  240/240 same-template honest validators in our negative control,
  the relative rule flags 0/240 while keeping copier recall.
  Every flag ships an evidence tier and alternative explanations:
  audit evidence, never proof of copying.
- Sybil clusters: miner support vectors across validators with
  cosine > 0.999 and total support within 1% (relative). An earlier
  absolute tolerance false-positived on high-support honest pairs;
  the relative rule cut extra clusters from 33 to 2 over 50 seeds.
- Every flag carries evidence: epochs observed, median-hugging
  persistence, and a confidence tier (low <3 epochs). Clusters ship
  with min pair cosine and are leads, not proof.
- Cartel excess: mean overweight vs consensus per validator.

## Validation (synthetic ground truth)
50 seeds (`eval summary 50`): copier precision 1.00, recall 1.00,
sybil 50/50, 2 extra clusters total. Negative control (all-honest
same-template subnets, `evaluate_negative_control`): 0 false flags
in 240 validators at each noise level sigma 0.45/0.25/0.15/0.08. Synthetic truth is
not real-chain proof — thresholds are parameters
(`analyze(data, sybil_cosine=..., sybil_rel_tol=...)`) to calibrate
on a subnet's own exports. Treat clusters as investigation leads.

Built for the 2026 Bittensor Global Hackathon (Track 2: Tools).
See [PITCH.md](PITCH.md) and [DEMO.md](DEMO.md). MIT licensed.

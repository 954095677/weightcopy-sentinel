# WeightCopy Sentinel — Bittensor Track 2 (Tools)

Forensics for subnet weight matrices: detect median-matching and lag
weight-copying validators, sybil miner clusters, and cartel excess from
epoch snapshots. Unlike a simulator, it audits weights that already exist
(on-chain exports or local logs) and reports evidence per validator.

## Run
```bash
python3 sentinel.py            # demo on synthetic ground truth
python3 sentinel.py eval 42 1 2 3   # precision/recall vs injected truth
python3 sentinel.py snapshots.json  # analyze real export
python3 -m pytest tests/ -q   # or: python3 tests/test_sentinel.py
```
Input JSON: `{"epochs":[{"epoch":0,"stake":{"v0":1.0},"weights":{"v0":{"m0":0.5}}}]}`

## Method
- Yuma consensus weight = stake-weighted median (kappa=0.5) per miner.
- Copier score combines L1 distance to median (too close = suspicious)
  and cosine to previous epoch consensus (lag copying).
- Sybil clusters: miner support vectors across validators with
  cosine > 0.995 and near-equal total support.
- Cartel excess: mean overweight vs consensus per validator.

## Validation (synthetic, 8 seeds)
Copier precision 1.00, recall 0.96 avg; injected sybil cluster found
8/8. Small false-positive sybil pairs among low-support miners remain a
known limit — treat clusters as investigation leads, not proof.
Reproduce: `python3 sentinel.py eval 42 1 2 3 4 5 6 7`

Built for the 2026 Bittensor Global Hackathon (Track 2: Tools).
See [PITCH.md](PITCH.md) and [DEMO.md](DEMO.md). MIT licensed.

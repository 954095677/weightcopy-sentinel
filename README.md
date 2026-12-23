# WeightCopy Sentinel — Bittensor Track 2 (Tools)

![logo](logo.svg)

Forensics for subnet weight matrices: detect median-matching,
stake-weighted-mean, lag-k and partial-topk weight-copying validators,
sybil miner clusters, and cartel excess from epoch snapshots. Unlike a simulator, it audits weights that already exist
(on-chain exports or local logs) and reports evidence per validator.

## Run
```bash
python3 sentinel.py            # demo on synthetic ground truth
python3 sentinel.py eval 42 1 2 3   # precision/recall vs injected truth
python3 sentinel.py eval summary 50  # aggregate over 50 seeds
python3 sentinel.py snapshots.json  # analyze real export
python3 sentinel.py attacks 20      # attack matrix vs injected truth
python3 sentinel.py stress 20       # shared-template stress negative control
python3 sentinel.py convert metagraph.json snapshots.json  # exporter
python3 sentinel.py --html snapshots.json report.html       # HTML report
python3 tests/test_sentinel.py      # 24 tests, no pytest needed
```
Input JSON: `{"epochs":[{"epoch":0,"stake":{"v0":1.0},"weights":{"v0":{"m0":0.5}}}]}`

## Results at a glance (synthetic ground truth, reproducible above)
| Check | Result |
|---|---|
| Copier precision / recall, 50 seeds | 1.00 / 1.00 |
| Attack matrix, 6 kinds x 20 seeds | 20/20 each, 0 honest false flags |
| Same-template negative control | 0/240 false flags at sigma 0.45/0.25/0.15/0.08 |
| Shared-template stress, temporal evidence q<0.05 | 0/240 false flags |
| Sybil clusters, 50 seeds | 50/50 found, 2 extra total |
| Tests | 24 passed |

**Limitation, plainly:** validation is synthetic, not real-chain proof.
Flags are statistical audit evidence with alternative explanations —
anomaly is not proof of copying. Calibrate thresholds on your
subnet's own exports before acting on a flag.

## Method
- Yuma consensus weight = stake-weighted median (kappa=0.5) per miner.
- Four copier signals, all subnet-relative: L1 to the stake-weighted
  median, L1 to the leave-one-out stake-weighted mean (the historical
  averaging attack), cosine to consensus lagged k=1..3 epochs
  (commit-reveal reveal periods span tempos), and top-k-restricted L1
  (partial copiers who copy only the head). Each distance is judged
  against this subnet's own median dispersion, not an absolute
  threshold; the report names the dominant signal per validator.
- Chain-detail alignment before any math: inactive validators
  (zero stake / all-zero weights) are excluded and self-weights
  removed, mirroring on-chain processing; detection is verified
  robust to u16 weight quantization. Honest validators sharing a template/judge
  legitimately converge (Yuma rewards it); an absolute rule flagged
  240/240 same-template honest validators in our negative control,
  the relative rule flags 0/240 while keeping copier recall.
  Every flag ships an evidence tier and alternative explanations:
  audit evidence, never proof of copying.
- Temporal evidence (round-2 partner synthesis): similarity alone
  cannot separate copying from honest convergence, so each validator
  also gets lag-vs-current evidence — epochs count only when consensus
  actually moved (drift gate), a lag win is being closer to last
  epoch's consensus than to the current one, aggregated with a
  binomial test and Benjamini-Hochberg FDR across validators
  (`temporal_evidence` in the JSON: informative epochs, lag wins,
  mean advantage, p, q). Static honest convergence cannot win.
- Sybil clusters: miner support vectors across validators with
  cosine > 0.999 and total support within 1% (relative). An earlier
  absolute tolerance false-positived on high-support honest pairs;
  the relative rule cut extra clusters from 33 to 2 over 50 seeds.
- Every flag carries evidence: epochs observed, median-hugging
  persistence, and a confidence tier (low <3 epochs). Clusters ship
  with min pair cosine and are leads, not proof.
- Graded verdict ladder (`verdict` in JSON/HTML): CLEAR / WATCH /
  SUSPECT / HIGH-CONFIDENCE, combining score, persistence, epochs
  observed and temporal FDR q. It grades statistical evidence for
  investigation priority — the top grade is still not proof of
  copying, and alternative explanations ship with every flag.
- Cartel excess: mean overweight vs consensus per validator.

## Validation (synthetic ground truth)
50 seeds (`eval summary 50`): copier precision 1.00, recall 1.00,
sybil 50/50, 2 extra clusters total. Attack matrix
(`attacks 20`, one injected attacker among honest validators, 20 seeds
each): median 20/20, weighted-mean 20/20, lag-2 20/20, lag-3 20/20,
partial-topk 20/20, noisy-median 20/20, honest false flags 0 in all
120 runs. (The previous median+lag-1-only version caught partial
copiers 1/20; the top-k signal is the round-2 gain.) Negative control (all-honest
same-template subnets, `evaluate_negative_control`): 0 false flags
in 240 validators at each noise level sigma 0.45/0.25/0.15/0.08. Synthetic truth is
not real-chain proof — thresholds are parameters
(`analyze(data, sybil_cosine=..., sybil_rel_tol=...)`) to calibrate
on a subnet's own exports. Treat clusters as investigation leads.

Built for the 2026 Bittensor Global Hackathon (Track 2: Tools).
See [PITCH.md](PITCH.md) and [DEMO.md](DEMO.md). MIT licensed.

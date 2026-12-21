# Demo script (3.5–4 minutes, official requirement 3–5)

Captioned video: `weightcopy-sentinel-demo-v3.mp4` (repo root copy in
submission folder). Every number/command below is real and reproducible.

## 0:00–0:40 Problem
Yuma clips validator weights at the stake-weighted median (kappa=0.5).
Copying the public consensus — or last epoch's — earns dividends
without evaluating miners. Commit-reveal hides weights temporarily;
once revealed, nobody audits them. Sentinel does.

## 0:40–1:30 Run it
`python3 sentinel.py` — summary flags v9/v10/v11; each validator shows
median_l1, lag_cosine, copier_score, persistence 1.0, confidence.
Honest validators: median_l1 ~0.29, score <0.2, unflagged.

## 1:30–2:30 Prove it
`python3 sentinel.py eval 42 1 2 3 4 5 6 7` then
`python3 sentinel.py eval summary 50` and `python3 tests/test_sentinel.py`
(7 passed). 50 seeds: precision 1.00, recall 1.00, sybil 50/50.

## 2:30–3:20 Sybil + cartel + honest limits
Cluster m0+sybil0–3 with min_pair_cosine evidence; top excess
validators. Limit disclosed: synthetic validation, thresholds need
per-subnet calibration, clusters are leads not proof. The relative
support tolerance cut extra clusters 33 -> 2 over 50 seeds.

## 3:20–4:00 Who uses it / close
Subnet owners audit epoch exports before dividends compound;
validators self-audit to prove independent evaluation. Pure stdlib,
JSON in / JSON evidence out. github.com/954095677/weightcopy-sentinel

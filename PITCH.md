# WeightCopy Sentinel — Pitch (2026 Bittensor Global Hackathon, Track 2: Tools)

## One-liner
Forensics for subnet weight matrices: point it at epoch snapshots of
validator→miner weights and it flags median-matching, weighted-mean,
lag-k and partial-topk weight-copying validators, sybil miner clusters, and cartel excess —
with per-validator evidence, in pure Python stdlib.

## Problem
Yuma consensus pays validators for agreeing with the stake-weighted
median. That creates a free-riding shortcut: instead of evaluating
miners, a validator can copy the public consensus (or last epoch's
consensus) and still earn dividends. Commit-reveal raises the bar but
does not audit history, and subnet owners have no lightweight tool to
ask: "which of my validators actually evaluate miners, and which are
hugging the median?" The same weight matrix also hides sybil miner
clusters (one operator, many miner IDs with identical support) and
cartel overweighting.

Simulators answer "what would happen if…". Sentinel audits weights
that already exist — on-chain exports or local logs — and reports
evidence per validator.

## How it works
1. Recompute Yuma consensus per epoch: stake-weighted median
   (kappa = 0.5) per miner.
2. Copier score per validator combines four subnet-relative signals:
   - L1 distance to the median (median-matching)
   - L1 to the leave-one-out stake-weighted mean (averaging attack)
   - cosine to consensus lagged k=1..3 epochs (lag copying)
   - top-k-restricted L1 (partial copying of the head only)
   The report names the dominant signal; honest same-template
   convergence is not flagged (negative control below).
3. Sybil clusters: miner support vectors across validators with
   cosine > 0.999 and total support within 1% (relative).
4. Cartel excess: mean overweight vs consensus per validator.

Input is a small JSON export; output is JSON evidence. No chain
connection, no keys, no dependencies — runs anywhere Python 3 runs.

## Validation (auditable, not vibes)
Synthetic ground truth with injected copiers (2 median-matching +
1 lag) and a 4-clone sybil cluster:

- Copier precision **1.00**, recall **1.00** (50 seeds)
- Injected sybil cluster recovered **50/50**
- Attack matrix (20 seeds each): median / weighted-mean / lag-2 /
  lag-3 / partial-topk / noisy-median attackers caught **20/20**
  each, **0** honest false flags in 120 runs
- Negative control: all-honest same-template subnets, **0/240**
  false flags at each noise level sigma 0.45/0.25/0.15/0.08
- Reproduce: `python3 sentinel.py eval summary 50` and
  `python3 sentinel.py attacks 20`
- Tests: `python3 tests/test_sentinel.py` → 24 passed

Known limit, stated plainly: low-support miners occasionally form
false-positive sybil pairs. Clusters are investigation leads, not proof.

## Who it's for
Subnet owners auditing validator quality, validators checking their
own footprint, and researchers studying incentive abuse — anyone who
can export epoch weight snapshots.

## Roadmap
- Live Bittensor SDK exporter: pull weight history straight from
  chain (file-based metagraph converter already included:
  `sentinel.py convert`, plus `--html` evidence reports)
- Per-epoch time series + alerting when a validator's copier score
  crosses threshold
- Threshold calibration against labeled real subnet data

## Links
- Code: https://github.com/954095677/weightcopy-sentinel
- Demo script: DEMO.md

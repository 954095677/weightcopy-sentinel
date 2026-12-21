# WeightCopy Sentinel — Pitch (2026 Bittensor Global Hackathon, Track 2: Tools)

## One-liner
Forensics for subnet weight matrices: point it at epoch snapshots of
validator→miner weights and it flags median-matching and lag
weight-copying validators, sybil miner clusters, and cartel excess —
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
2. Copier score per validator combines two signals:
   - L1 distance to the median (suspiciously close = median-matching)
   - cosine to the *previous* epoch's consensus (lag copying)
3. Sybil clusters: miner support vectors across validators with
   cosine > 0.995 and near-equal total support.
4. Cartel excess: mean overweight vs consensus per validator.

Input is a small JSON export; output is JSON evidence. No chain
connection, no keys, no dependencies — runs anywhere Python 3 runs.

## Validation (auditable, not vibes)
Synthetic ground truth with injected copiers (2 median-matching +
1 lag) and a 4-clone sybil cluster, 8 seeds:

- Copier precision **1.00**, recall **1.00** (50 seeds)
- Injected sybil cluster recovered **8/8**
- Reproduce: `python3 sentinel.py eval 42 1 2 3 4 5 6 7`
- Tests: `python3 tests/test_sentinel.py` → 7 passed

Known limit, stated plainly: low-support miners occasionally form
false-positive sybil pairs. Clusters are investigation leads, not proof.

## Who it's for
Subnet owners auditing validator quality, validators checking their
own footprint, and researchers studying incentive abuse — anyone who
can export epoch weight snapshots.

## Roadmap
- Bittensor SDK exporter: pull weight history straight from chain
  into the snapshot format
- Per-epoch time series + alerting when a validator's copier score
  crosses threshold
- Threshold calibration against labeled real subnet data
- HTML report view for non-technical subnet owners

## Links
- Code: https://github.com/954095677/weightcopy-sentinel
- Demo script: DEMO.md

# Demo script (~2 minutes)

Record terminal + voiceover (or captions). Every command below is real
and reproducible from a fresh clone.

## 0:00–0:20 — Problem
"Yuma pays validators for agreeing with the stake-weighted median.
So a validator can skip evaluating miners, copy the consensus, and
still earn. WeightCopy Sentinel audits epoch weight snapshots and
flags the copiers — plus sybil miner clusters and cartel excess."

## 0:20–0:50 — Run the demo (synthetic ground truth)
```bash
git clone https://github.com/954095677/weightcopy-sentinel
cd weightcopy-sentinel
python3 sentinel.py
```
Point at output: validators v9/v10/v11 `flagged: true` with
copier_score > 0.8 and tiny `median_l1`; honest validators stay
unflagged. Show `sybil_clusters` containing m0 + sybil0–3.

## 0:50–1:20 — Prove it, don't claim it
```bash
python3 sentinel.py eval 42 1 2 3 4 5 6 7
python3 tests/test_sentinel.py
```
"Eight seeds, injected truth: precision 1.00, recall 0.96 average,
sybil cluster found 8 out of 8. Tests pass. And the README states
the known limit — low-support miners can false-positive as sybil
pairs; clusters are leads, not proof."

## 1:20–1:50 — Real data path
Show input format (README): export epoch snapshots as JSON
`{"epochs":[{"epoch":0,"stake":{...},"weights":{...}}]}`, then
```bash
python3 sentinel.py snapshots.json
```
"Same analysis on real exports. Pure stdlib, no keys, no chain
connection needed."

## 1:50–2:00 — Close
"Track 2 Tools: a small, auditable forensics tool subnet owners can
run today. Roadmap: SDK exporter, alerting, calibrated thresholds."

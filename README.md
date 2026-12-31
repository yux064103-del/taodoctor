# TaoDoctor — Bittensor subnet health analyzer & log troubleshooter

**Track:** 2026 Bittensor Global Hackathon, Track 2 — Developer Tools & Infrastructure
(monitoring/analytics + docs assistant).

Subnet operators lose emissions quietly: a miner dies, an axon stops serving,
incentive concentrates on one UID, half the active miners earn zero — and the
dashboard only shows raw numbers. TaoDoctor turns a metagraph export you
already have into **operator alerts with a next action**, and turns a raw
miner/validator log into **a diagnosis with fix steps**. Offline, read-only,
zero dependencies.

## Why this exists

- Existing explorers show *state*; operators need *what is wrong and what to do next*.
- New miners drown in logs. The same ten failures (axon unreachable, CUDA OOM,
  weight rate-limit, stale version…) cause most downtime; TaoDoctor names them
  and gives the fix checklist a docs page would.
- **Safe by design:** no wallet, no private keys, no transactions, no paid
  API, no network calls. It only reads files you hand it — so it can run in CI,
  on an air-gapped box, or on a judge's laptop in under a minute.

## Quick start (Python 3.10+, standard library only)

```bash
python3 taodoctor.py demo                                   # bundled sample data
python3 taodoctor.py analyze examples/metagraph_sample.csv --html report.html --json summary.json
python3 taodoctor.py analyze my_export.json --fail-on-critical   # CI gate: exit 2 on critical
python3 taodoctor.py diagnose examples/miner_log_sample.txt
python3 -m unittest discover -s tests -v                    # test suite
```

## What it checks

Input: CSV or JSON metagraph export. Column aliases are normalized
(`neuron_uid`/`uid`, `total_stake`/`stake`, …), messy values are coerced
(`"12,400.5"`, `"42%"`), duplicate UIDs and bad rows are reported — never
silently guessed.

| Alert | Meaning | Operator action |
|---|---|---|
| `STALE` (critical) | Neuron not updated for >7,200 blocks (~24h) | Likely dead; restart/replace before deregistration |
| `NO_VALIDATORS` (critical) | No validator-permit neurons | Weights cannot be set; check permit/stake |
| `INACTIVE` | Registered but inactive neurons | Check axon serving / uptime |
| `ZERO_INCENTIVE` | >30% of active miners earn zero | Scoring too winner-take-all, or miners failing validation |
| `CONCENTRATION` | Incentive HHI > 0.25, with top-5 share | Check weight-copying / collusion / dominant miner |
| `LOW_TRUST` | Validators with trust < 0.5 | Weights diverge from consensus; check version/config |

Snapshot metrics: active ratio, validator/miner counts, total stake, stake
Gini, incentive HHI, top-5 incentive share.

Log diagnosis covers: connection refused, timeouts, insufficient balance,
already-registered hotkey, `set_weights` failures, CUDA OOM, version mismatch,
axon not serving, rate limits, and auth errors — each with likely cause,
evidence lines, and fix steps.

## Output formats (interoperability)

- JSON summary + alerts (machine-readable, CI-friendly exit codes)
- Self-contained HTML report (shareable, no external assets)
- Plain CLI text for terminal workflows

## Roadmap

1. Optional live mode via public subtensor endpoint (still read-only, no keys).
2. Epoch-over-epoch diff: alert when a UID's incentive/stake moves abnormally.
3. More log signatures contributed per subnet; EN/ZH bilingual fix guides.
4. Webhook alerting (operator's own endpoint) on new critical findings.

## Business model

Free open-source core for operators; paid hosted monitoring (multi-subnet
history, diffing, webhooks) for subnet teams who want it run for them.
The tool itself never touches funds.

## Disclosure

- **New project**, built during the hackathon period (started 2026-12-31).
  No pre-existing codebase; sample data in `examples/` is synthetic.
- **AI assistance:** this prototype was developed with AI coding assistance
  (code, tests, and documentation), directed and reviewed by the entrant.
  The official hackathon page does not state an AI policy; this disclosure is
  made proactively for transparency.
- Not financial advice. TaoDoctor reports operational anomalies; it does not
  rate investment quality or guarantee emissions.

## License

MIT. See [LICENSE](LICENSE).

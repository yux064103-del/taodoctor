# TaoDoctor demo script (target ≤ 3 minutes)

Record terminal + generated HTML report. No wallet, no keys, no live funds on screen.

1. **Hook (0:00–0:20)** — "Your subnet can be bleeding emissions while the
   dashboard looks fine. TaoDoctor reads a metagraph export and tells the
   operator what is wrong and what to do next. Offline, read-only, no keys."
2. **Analyze (0:20–1:20)** — Run:
   `python3 taodoctor.py analyze examples/metagraph_sample.csv --html report.html`
   Point at: cleaning report (duplicate UID dropped, bad row flagged, "42%"
   coerced), then alerts — STALE dead miners, CONCENTRATION HHI with top-5
   share, ZERO_INCENTIVE, LOW_TRUST validator. Each alert has an action.
3. **HTML report (1:20–1:50)** — Open `report.html`: snapshot metrics + alert
   table. "One file you can send to your team."
4. **Log diagnosis (1:50–2:30)** — Run:
   `python3 taodoctor.py diagnose examples/miner_log_sample.txt`
   Show CUDA OOM / connection refused / set_weights rate-limit each mapped to
   cause + fix steps. "This is the docs assistant for the 2 a.m. pager."
5. **CI gate + tests (2:30–2:50)** — `python3 -m unittest discover -s tests`
   and mention `--fail-on-critical` exit code for automation.
6. **Close (2:50–3:00)** — Roadmap: live read-only mode, epoch diffing,
   webhook alerts; free core, hosted monitoring for subnet teams.

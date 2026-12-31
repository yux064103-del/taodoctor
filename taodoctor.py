#!/usr/bin/env python3
"""TaoDoctor — offline Bittensor subnet health analyzer + log troubleshooter.

Read-only by design: no wallet, no private keys, no transactions, no paid API.
Input is a metagraph export (CSV/JSON) you already have, or a miner/validator
log file. Output is a JSON alert list and a self-contained HTML report that a
subnet operator can act on in minutes.

Built for the 2026 Bittensor Global Hackathon, Track 2: Developer Tools &
Infrastructure (monitoring/analytics + docs assistant).
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- data model

ALIASES = {
    "uid": ("uid", "neuron_uid", "id"),
    "hotkey": ("hotkey", "hot_key", "address"),
    "stake": ("stake", "total_stake", "tao_stake"),
    "incentive": ("incentive", "incentives"),
    "emission": ("emission", "emissions"),
    "trust": ("trust", "validator_trust"),
    "active": ("active", "is_active"),
    "last_update": ("last_update", "last_update_block", "updated_at_block"),
    "validator_permit": ("validator_permit", "is_validator", "permit"),
}


@dataclass
class Neuron:
    uid: int
    hotkey: str = ""
    stake: float = 0.0
    incentive: float = 0.0
    emission: float = 0.0
    trust: float = 0.0
    active: bool = True
    last_update: int = 0
    validator_permit: bool = False


@dataclass
class CleaningReport:
    rows_in: int = 0
    rows_out: int = 0
    duplicates_dropped: int = 0
    bad_rows: list = field(default_factory=list)
    coerced_cells: int = 0


def _pick(row: dict, names) -> object:
    lower = {str(k).strip().lower(): v for k, v in row.items()}
    for n in names:
        if n in lower and lower[n] not in (None, ""):
            return lower[n]
    return None


def _to_float(value, report: CleaningReport) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("τ", "").replace("TAO", "").strip()
    if text.endswith("%"):
        report.coerced_cells += 1
        return float(text[:-1]) / 100.0
    if text != str(value).strip():
        report.coerced_cells += 1
    return float(text)


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y", "active")


def clean_rows(rows: list[dict]) -> tuple[list[Neuron], CleaningReport]:
    """Normalize a messy metagraph export: alias columns, coerce numbers,
    drop duplicate UIDs (keep last), and report every repair instead of
    silently guessing."""
    report = CleaningReport(rows_in=len(rows))
    by_uid: dict[int, Neuron] = {}
    for i, row in enumerate(rows):
        try:
            uid_raw = _pick(row, ALIASES["uid"])
            if uid_raw is None:
                raise ValueError("missing uid")
            uid = int(float(str(uid_raw).strip()))
            neuron = Neuron(
                uid=uid,
                hotkey=str(_pick(row, ALIASES["hotkey"]) or ""),
                stake=_to_float(_pick(row, ALIASES["stake"]), report),
                incentive=_to_float(_pick(row, ALIASES["incentive"]), report),
                emission=_to_float(_pick(row, ALIASES["emission"]), report),
                trust=_to_float(_pick(row, ALIASES["trust"]), report),
                active=_to_bool(_pick(row, ALIASES["active"]) if _pick(row, ALIASES["active"]) is not None else True),
                last_update=int(_to_float(_pick(row, ALIASES["last_update"]), report)),
                validator_permit=_to_bool(_pick(row, ALIASES["validator_permit"]) or False),
            )
        except (ValueError, TypeError) as exc:
            report.bad_rows.append({"row": i, "reason": str(exc)})
            continue
        if uid in by_uid:
            report.duplicates_dropped += 1
        by_uid[uid] = neuron
    neurons = [by_uid[u] for u in sorted(by_uid)]
    report.rows_out = len(neurons)
    return neurons, report


def load_rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            for key in ("neurons", "metagraph", "rows", "data"):
                if isinstance(data.get(key), list):
                    return data[key]
            return [data]
        return data
    return list(csv.DictReader(text.splitlines()))


# ------------------------------------------------------------------- metrics

def hhi(values: list[float]) -> float:
    """Herfindahl-Hirschman concentration index of shares, 0..1."""
    total = sum(values)
    if total <= 0:
        return 0.0
    return sum((v / total) ** 2 for v in values)


def gini(values: list[float]) -> float:
    vals = sorted(v for v in values if v >= 0)
    n = len(vals)
    if n == 0 or sum(vals) == 0:
        return 0.0
    cum = sum((i + 1) * v for i, v in enumerate(vals))
    return (2 * cum) / (n * sum(vals)) - (n + 1) / n


@dataclass
class Alert:
    severity: str  # critical | warning | info
    code: str
    message: str
    uids: list = field(default_factory=list)
    action: str = ""


def analyze(neurons: list[Neuron], stale_blocks: int = 7200) -> dict:
    """Subnet health snapshot + operator alerts.

    stale_blocks default 7200 ≈ 24h at 12s blocks: a neuron that has not
    updated in a day is deregistration bait on most subnets.
    """
    alerts: list[Alert] = []
    n = len(neurons)
    if n == 0:
        return {"neurons": 0, "alerts": [Alert("critical", "EMPTY", "No neurons in export.").__dict__]}

    active = [x for x in neurons if x.active]
    validators = [x for x in neurons if x.validator_permit]
    miners = [x for x in neurons if not x.validator_permit]
    max_block = max((x.last_update for x in neurons), default=0)

    inc_hhi = hhi([x.incentive for x in miners])
    top5 = sorted((x.incentive for x in miners), reverse=True)[:5]
    total_inc = sum(x.incentive for x in miners)
    top5_share = (sum(top5) / total_inc) if total_inc > 0 else 0.0

    inactive = [x.uid for x in neurons if not x.active]
    if inactive:
        alerts.append(Alert("warning", "INACTIVE", f"{len(inactive)} inactive neurons still registered.",
                            inactive[:20], "Check axon serving / process uptime; inactive UIDs waste slots."))
    stale = [x.uid for x in neurons if max_block and max_block - x.last_update > stale_blocks]
    if stale:
        alerts.append(Alert("critical", "STALE", f"{len(stale)} neurons not updated for >{stale_blocks} blocks.",
                            stale[:20], "Likely dead miners/validators; expect deregistration. Restart or replace."))
    zero_inc_active = [x.uid for x in miners if x.active and x.incentive == 0]
    if miners and len(zero_inc_active) / max(len(miners), 1) > 0.3:
        alerts.append(Alert("warning", "ZERO_INCENTIVE",
                            f"{len(zero_inc_active)}/{len(miners)} active miners earn zero incentive.",
                            zero_inc_active[:20],
                            "Scoring may be too winner-take-all, or these miners fail validation. Sample their outputs."))
    if inc_hhi > 0.25:
        alerts.append(Alert("warning", "CONCENTRATION",
                            f"Incentive concentration HHI={inc_hhi:.3f} (>0.25 = highly concentrated); top-5 miners take {top5_share:.0%}.",
                            [], "Check for weight-copying / collusion / one dominant miner; review incentive curve."))
    if not validators:
        alerts.append(Alert("critical", "NO_VALIDATORS", "No validator-permit neurons in export.",
                            [], "Weights cannot be set; check permit threshold and validator stake."))
    low_trust = [x.uid for x in validators if x.trust and x.trust < 0.5]
    if low_trust:
        alerts.append(Alert("info", "LOW_TRUST", f"{len(low_trust)} validators with trust < 0.5.",
                            low_trust[:20], "Their weights diverge from consensus; check validator version/config."))
    if not alerts:
        alerts.append(Alert("info", "HEALTHY", "No anomalies detected in this snapshot.", [], "Keep monitoring each epoch."))

    return {
        "neurons": n,
        "active": len(active),
        "active_ratio": round(len(active) / n, 4),
        "validators": len(validators),
        "miners": len(miners),
        "total_stake_tao": round(sum(x.stake for x in neurons), 4),
        "stake_gini": round(gini([x.stake for x in neurons]), 4),
        "incentive_hhi": round(inc_hhi, 4),
        "top5_incentive_share": round(top5_share, 4),
        "max_last_update_block": max_block,
        "alerts": [a.__dict__ for a in alerts],
    }


# -------------------------------------------------------------- log diagnosis

PATTERNS = [
    (r"connection refused|ECONNREFUSED", "Axon/endpoint not reachable",
     "Miner axon is down, wrong port, or firewall blocks the validator.",
     ["Confirm miner process is running", "Check axon port is open and matches registration",
      "Test from outside: curl the axon endpoint"]),
    (r"timed? ?out|deadline exceeded", "Request timeout",
     "Miner responds slower than the validator timeout, or network path is congested.",
     ["Profile miner latency under load", "Reduce payload/model size or add caching",
      "Check validator timeout config for this subnet"]),
    (r"insufficient (balance|funds)|not enough tao", "Insufficient balance",
     "Wallet cannot cover registration/recycle cost or transaction fees.",
     ["Check coldkey balance", "Re-check current registration cost before retrying (it floats)"]),
    (r"already registered|uid.*exists", "Hotkey already registered",
     "This hotkey already holds a UID on the subnet.",
     ["Reuse the existing UID instead of re-registering", "Or register a fresh hotkey deliberately"]),
    (r"set_weights|weight.*(fail|error|rejected)", "Weight setting failed",
     "Validator weight submission was rejected (rate limit, permit, or stale block).",
     ["Confirm validator permit and stake", "Respect weights rate limit (blocks between sets)",
      "Sync chain state and retry next epoch"]),
    (r"cuda out of memory|CUDA OOM|out of memory", "GPU out of memory",
     "Model/batch exceeds VRAM on the miner.",
     ["Lower batch size / sequence length", "Use quantization or a smaller checkpoint",
      "Free other GPU processes"]),
    (r"version mismatch|incompatible.*version|spec version", "Version mismatch",
     "Miner/validator code or chain spec version is out of date.",
     ["Pull latest subnet repo release", "Upgrade bittensor SDK", "Restart after upgrade"]),
    (r"axon.*not serving|not serving|no axon", "Axon not serving",
     "Miner registered but its axon server is not announcing/serving.",
     ["Start axon before/while registering", "Verify external IP/port announcement"]),
    (r"rate limit|too many requests|429", "Rate limited",
     "An upstream API or chain endpoint is throttling requests.",
     ["Add backoff + jitter", "Cache responses", "Use your own subtensor endpoint if allowed"]),
    (r"permission denied|unauthorized|401|403", "Auth/permission error",
     "Missing or wrong credentials for an external service the miner depends on.",
     ["Check env vars are loaded (never commit keys)", "Rotate exposed keys immediately"]),
]


def diagnose_log(text: str) -> list[dict]:
    findings = []
    lines = text.splitlines()
    for pattern, title, cause, fixes in PATTERNS:
        hits = [ln.strip()[:200] for ln in lines if re.search(pattern, ln, re.I)]
        if hits:
            findings.append({"issue": title, "likely_cause": cause,
                             "evidence_lines": hits[:3], "occurrences": len(hits),
                             "fix_steps": fixes})
    if not findings:
        findings.append({"issue": "No known pattern matched", "likely_cause":
                         "Log does not contain a signature TaoDoctor knows yet.",
                         "evidence_lines": [], "occurrences": 0,
                         "fix_steps": ["Search the subnet repo issues with the exact error string",
                                       "Attach this log (keys redacted) when asking for help"]})
    return findings


# ------------------------------------------------------------------- reports

def render_html(summary: dict, cleaning: CleaningReport, title: str = "Subnet health") -> str:
    rows = "".join(
        f"<tr><td>{html.escape(a['severity'])}</td><td>{html.escape(a['code'])}</td>"
        f"<td>{html.escape(a['message'])}</td><td>{html.escape(', '.join(map(str, a['uids'])) or '—')}</td>"
        f"<td>{html.escape(a['action'])}</td></tr>"
        for a in summary.get("alerts", []))
    stats = "".join(f"<li><b>{html.escape(k)}</b>: {html.escape(str(v))}</li>"
                    for k, v in summary.items() if k != "alerts")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>TaoDoctor — {html.escape(title)}</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem;max-width:960px}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:.4rem;text-align:left}}
tr td:first-child{{font-weight:600}}</style></head><body>
<h1>TaoDoctor — {html.escape(title)}</h1>
<p>Read-only offline analysis. No wallet, no keys, no transactions.</p>
<h2>Snapshot</h2><ul>{stats}</ul>
<p>Cleaning: {cleaning.rows_in} rows in → {cleaning.rows_out} neurons,
{cleaning.duplicates_dropped} duplicates dropped, {len(cleaning.bad_rows)} bad rows,
{cleaning.coerced_cells} cells coerced.</p>
<h2>Alerts</h2><table><tr><th>Severity</th><th>Code</th><th>Finding</th><th>UIDs</th><th>Operator action</th></tr>
{rows}</table></body></html>"""


# ----------------------------------------------------------------------- CLI

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="taodoctor", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_an = sub.add_parser("analyze", help="Analyze a metagraph CSV/JSON export")
    p_an.add_argument("input")
    p_an.add_argument("--html", help="Write HTML report to this path")
    p_an.add_argument("--json", help="Write JSON summary to this path")
    p_an.add_argument("--stale-blocks", type=int, default=7200)
    p_an.add_argument("--fail-on-critical", action="store_true",
                      help="Exit 2 if any critical alert (CI gate)")

    p_dg = sub.add_parser("diagnose", help="Diagnose a miner/validator log file")
    p_dg.add_argument("input")

    sub.add_parser("demo", help="Run on bundled sample data")

    args = parser.parse_args(argv)
    here = Path(__file__).resolve().parent

    if args.cmd == "demo":
        rows = load_rows(here / "examples" / "metagraph_sample.csv")
        neurons, cleaning = clean_rows(rows)
        summary = analyze(neurons)
        print(json.dumps({"cleaning": cleaning.__dict__, "summary": summary}, indent=2))
        log = (here / "examples" / "miner_log_sample.txt").read_text(encoding="utf-8")
        print(json.dumps({"diagnosis": diagnose_log(log)}, indent=2))
        return 0

    if args.cmd == "analyze":
        rows = load_rows(Path(args.input))
        neurons, cleaning = clean_rows(rows)
        summary = analyze(neurons, stale_blocks=args.stale_blocks)
        payload = {"cleaning": cleaning.__dict__, "summary": summary}
        print(json.dumps(payload, indent=2))
        if args.json:
            Path(args.json).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        if args.html:
            Path(args.html).write_text(render_html(summary, cleaning), encoding="utf-8")
        if args.fail_on_critical and any(a["severity"] == "critical" for a in summary["alerts"]):
            return 2
        return 0

    if args.cmd == "diagnose":
        text = Path(args.input).read_text(encoding="utf-8", errors="replace")
        print(json.dumps({"diagnosis": diagnose_log(text)}, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

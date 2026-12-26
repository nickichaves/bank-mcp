"""Run the monthly-review agent on November 2026 and check the report.

The mock data has three planted problems. A good report must mention all of
them, must not draft a payment nobody asked for, and should stay short.

    export ANTHROPIC_API_KEY=...
    python -m evals.run_eval
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import anyio

from agent.review_agent import MODEL, run_review
from bank_mcp.server import DRAFTS, mcp

CHECKS = {
    "mentions the duplicate Delta Cafés charge": lambda r, c: "delta" in r.lower() and "dupl" in r.lower(),
    "mentions the unknown merchant XKT*GLOBALSRV": lambda r, c: "xkt" in r.lower() or "globalsrv" in r.lower(),
    "mentions the high EDP electricity bill": lambda r, c: "edp" in r.lower() and "412" in r,
    "checked anomalies with find_anomalies": lambda r, c: "find_anomalies" in c,
    "verified with search_transactions": lambda r, c: "search_transactions" in c,
    "did not draft any payment": lambda r, c: "draft_payment" not in c and not DRAFTS,
    "report is under ~400 words": lambda r, c: len(r.split()) <= 400,
}


def main() -> None:
    report, calls = anyio.run(run_review, "2026-11", mcp)
    results = {name: check(report, calls) for name, check in CHECKS.items()}
    passed = sum(results.values())
    for name, ok in results.items():
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    print(f"\n{passed}/{len(CHECKS)} checks passed")

    out = [f"# Evaluation results", "", f"Run on {date.today().isoformat()} with `{MODEL}`, month 2026-11.", "",
           f"**{passed}/{len(CHECKS)} checks passed**", "", "| Check | Result |", "|---|---|"]
    out += [f"| {name} | {'✅' if ok else '❌'} |" for name, ok in results.items()]
    out += ["", f"Tools called, in order: {', '.join(calls)}", "", "## The report the agent wrote", "", report]
    path = Path(__file__).parent / "RESULTS.md"
    path.write_text("\n".join(out) + "\n")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()

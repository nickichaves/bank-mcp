"""An MCP server that exposes a (mock) business bank account to AI assistants.

Read-only tools for balances, transactions and analysis, plus ONE write tool
that only creates a payment *draft*. Executing a payment always needs a human
in the bank's own app: the assistant can prepare, never move money.

Run with Claude Desktop / Claude Code (see README), or:
    python -m bank_mcp.server
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from decimal import Decimal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from .data import ACCOUNTS, TRANSACTIONS, to_decimal

mcp = MCPServer("mock-bank")
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
DRAFTS: dict[str, dict] = {}


def _account(account_id: str):
    for a in ACCOUNTS:
        if a.id == account_id:
            return a
    raise ToolError(f"Unknown account '{account_id}'. Use list_accounts to see valid ids.")


def _txs(account_id: str, start: str | None = None, end: str | None = None):
    _account(account_id)
    return [t for t in TRANSACTIONS if t.account_id == account_id
            and (start is None or t.date >= start) and (end is None or t.date <= end)]


@mcp.tool(annotations=READ_ONLY)
def list_accounts() -> list[dict]:
    """List the business's bank accounts with their current balance."""
    out = []
    for a in ACCOUNTS:
        balance = sum((to_decimal(t.amount) for t in TRANSACTIONS if t.account_id == a.id), Decimal("5000"))
        out.append({"id": a.id, "name": a.name, "iban": a.iban, "currency": a.currency,
                    "balance": str(balance)})
    return out


@mcp.tool(annotations=READ_ONLY)
def search_transactions(account_id: str, start_date: str | None = None, end_date: str | None = None,
                        merchant: str | None = None, category: str | None = None,
                        min_abs_amount: float | None = None, limit: int = 50) -> dict:
    """Search transactions. Dates are YYYY-MM-DD (inclusive). Negative amounts are money out.

    Returns at most `limit` rows plus the total count, so large results don't flood the context.
    """
    rows = _txs(account_id, start_date, end_date)
    if merchant:
        rows = [t for t in rows if merchant.lower() in t.merchant.lower()]
    if category:
        rows = [t for t in rows if t.category == category]
    if min_abs_amount is not None:
        rows = [t for t in rows if abs(to_decimal(t.amount)) >= Decimal(str(min_abs_amount))]
    return {"total_count": len(rows), "transactions": [t.as_dict() for t in rows[:limit]]}


@mcp.tool(annotations=READ_ONLY)
def spending_summary(account_id: str, month: str) -> dict:
    """Money in and out by category for a month (YYYY-MM), compared with the previous month."""
    year, mon = map(int, month.split("-"))
    prev = f"{year - (mon == 1)}-{12 if mon == 1 else mon - 1:02d}"

    def totals(m: str) -> dict[str, Decimal]:
        acc: dict[str, Decimal] = defaultdict(Decimal)
        for t in _txs(account_id, f"{m}-01", f"{m}-31"):
            acc[t.category] += to_decimal(t.amount)
        return acc

    cur, before = totals(month), totals(prev)
    cats = sorted(set(cur) | set(before))
    return {
        "month": month, "previous_month": prev,
        "by_category": {c: {"this_month": str(cur.get(c, 0)), "previous_month": str(before.get(c, 0)),
                            "change": str(cur.get(c, Decimal(0)) - before.get(c, Decimal(0)))} for c in cats},
        "net_this_month": str(sum(cur.values(), Decimal(0))),
    }


@mcp.tool(annotations=READ_ONLY)
def find_anomalies(account_id: str, month: str) -> list[dict]:
    """Flag possible problems in a month: same merchant + amount + day twice (possible duplicate),
    merchants never seen before, and recurring costs at least 50% above their usual level."""
    rows = _txs(account_id, f"{month}-01", f"{month}-31")
    history = _txs(account_id, end=f"{month}-01")
    known = {t.merchant for t in history}
    flags: list[dict] = []
    seen: dict[tuple, str] = {}
    for t in rows:
        key = (t.merchant, t.amount, t.date)
        if key in seen and to_decimal(t.amount) < 0:
            flags.append({"type": "possible_duplicate", "transaction_id": t.id, "duplicate_of": seen[key],
                          "merchant": t.merchant, "amount": t.amount, "date": t.date})
        seen[key] = t.id
        if t.merchant not in known and to_decimal(t.amount) < 0:
            flags.append({"type": "new_merchant", "transaction_id": t.id, "merchant": t.merchant,
                          "amount": t.amount, "date": t.date})
    by_merchant: dict[str, list[Decimal]] = defaultdict(list)
    for t in history:
        if to_decimal(t.amount) < 0:
            by_merchant[t.merchant].append(-to_decimal(t.amount))
    for t in rows:
        past = by_merchant.get(t.merchant, [])
        if len(past) >= 2 and t.category in ("utilities", "telecom", "software"):
            avg = sum(past) / len(past)
            if -to_decimal(t.amount) >= avg * Decimal("1.5"):
                flags.append({"type": "unusually_high", "transaction_id": t.id, "merchant": t.merchant,
                              "amount": t.amount, "usual_average": f"-{avg:.2f}", "date": t.date})
    return flags


@mcp.tool(annotations=READ_ONLY)
def list_subscriptions(account_id: str) -> list[dict]:
    """Recurring monthly payments (same merchant and same amount in at least 3 different months)."""
    months: dict[tuple[str, str], set[str]] = defaultdict(set)
    for t in _txs(account_id):
        if to_decimal(t.amount) < 0:
            months[(t.merchant, t.amount)].add(t.date[:7])
    return [{"merchant": m, "monthly_amount": a, "months_seen": sorted(ms)}
            for (m, a), ms in months.items() if len(ms) >= 3 and m != "Café Aurora Poupança"]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
def draft_payment(from_account_id: str, beneficiary_name: str, beneficiary_iban: str, amount: float,
                  reference: str) -> dict:
    """Prepare a payment DRAFT. This does not move any money: a person must approve it in the bank app."""
    _account(from_account_id)
    if amount <= 0:
        raise ToolError("Amount must be positive.")
    if len(beneficiary_iban.replace(" ", "")) < 15:
        raise ToolError("That doesn't look like a valid IBAN.")
    draft_id = f"draft_{uuid.uuid4().hex[:8]}"
    DRAFTS[draft_id] = {"draft_id": draft_id, "from": from_account_id, "to": beneficiary_name,
                        "iban": beneficiary_iban, "amount": f"{amount:.2f}", "reference": reference,
                        "status": "awaiting_human_approval"}
    return DRAFTS[draft_id]


if __name__ == "__main__":
    mcp.run()

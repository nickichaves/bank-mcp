import json
from types import SimpleNamespace

import anyio
import pytest
from mcp.client.client import Client

from agent.review_agent import run_review
from bank_mcp.server import DRAFTS, mcp


def call(name, args):
    async def go():
        async with Client(mcp) as c:
            return await c.call_tool(name, args)
    return anyio.run(go)


def data(result):
    sc = result.structured_content
    if sc is None:
        return json.loads(result.content[0].text)
    return sc["result"] if set(sc) == {"result"} else sc


def test_exposes_expected_tools():
    async def go():
        async with Client(mcp) as c:
            return {t.name for t in (await c.list_tools()).tools}
    assert anyio.run(go) == {"list_accounts", "search_transactions", "spending_summary", "find_anomalies",
                             "list_subscriptions", "draft_payment"}


def test_finds_all_planted_anomalies():
    flags = data(call("find_anomalies", {"account_id": "acc_main", "month": "2026-11"}))
    types = {(f["type"], f["merchant"]) for f in flags}
    assert ("possible_duplicate", "Delta Cafés") in types
    assert ("new_merchant", "XKT*GLOBALSRV 8841") in types
    assert ("unusually_high", "EDP Comercial") in types


def test_no_false_alarms_in_a_normal_month():
    assert data(call("find_anomalies", {"account_id": "acc_main", "month": "2026-10"})) == []


def test_unknown_account_returns_helpful_error():
    r = call("search_transactions", {"account_id": "nope"})
    assert r.is_error and "list_accounts" in r.content[0].text


def test_search_is_paginated():
    r = data(call("search_transactions", {"account_id": "acc_main", "limit": 5}))
    assert r["total_count"] > 5 and len(r["transactions"]) == 5


def test_draft_payment_never_executes():
    d = data(call("draft_payment", {"from_account_id": "acc_main", "beneficiary_name": "Delta Cafés",
                                    "beneficiary_iban": "PT50000000001111222233334", "amount": 10,
                                    "reference": "test"}))
    assert d["status"] == "awaiting_human_approval"
    assert DRAFTS[d["draft_id"]]["status"] == "awaiting_human_approval"


def test_read_only_tools_are_annotated():
    async def go():
        async with Client(mcp) as c:
            return {t.name: t.annotations for t in (await c.list_tools()).tools}
    ann = anyio.run(go)
    assert ann["search_transactions"].read_only_hint is True
    assert ann["draft_payment"].read_only_hint is False


class ScriptedLLM:
    def __init__(self, turns):
        self.turns = iter(turns)
        self.messages = self

    async def create(self, **kwargs):
        return SimpleNamespace(content=next(self.turns))


def test_agent_calls_mcp_tools_and_returns_report():
    llm = ScriptedLLM([
        [{"type": "tool_use", "id": "1", "name": "find_anomalies",
          "input": {"account_id": "acc_main", "month": "2026-11"}}],
        [{"type": "text", "text": "## Summary\nPossible duplicate from Delta Cafés."}],
    ])
    report, calls = anyio.run(run_review, "2026-11", mcp, llm)
    assert calls == ["find_anomalies"]
    assert "Delta" in report

"""An agent that uses the bank MCP server to write a monthly financial review.

It connects to the MCP server, hands Claude the server's tools, and lets Claude
decide which ones to call. The output is a short report a café owner can read
in two minutes: where the money went, what changed, what looks wrong, and
which subscriptions to reconsider.

    export ANTHROPIC_API_KEY=...
    python -m agent.review_agent --month 2026-11
    python -m agent.review_agent --month 2026-11 --stdio   # talk to the server over stdio, like Claude Desktop
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import anyio
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters

MODEL = os.getenv("AGENT_MODEL", "claude-sonnet-5-5")

SYSTEM = """You are a finance assistant for a small business owner who is not an accountant.
You have read access to their bank account through tools. Write a monthly review in plain language.

Process:
1. List accounts, then get the spending summary for the requested month.
2. Look for anomalies and check each one with search_transactions before mentioning it.
3. List subscriptions and point out any that may be worth reviewing.
4. Never claim something you didn't see in tool results. Quote amounts exactly.
5. Never draft a payment unless the user explicitly asked for one.

Report format (markdown, max ~300 words):
## Summary  (2-3 sentences: net result, biggest change vs last month)
## Things to check  (each anomaly with date, merchant, amount, and why it looks wrong)
## Subscriptions  (list, and which ones to review)
## Suggested next steps"""


def to_claude_tools(mcp_tools) -> list[dict]:
    """MCP tool definitions -> Anthropic tool definitions (they map almost 1:1)."""
    return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
            for t in mcp_tools]


def result_text(result) -> str:
    if result.structured_content is not None:
        return json.dumps(result.structured_content, ensure_ascii=False)
    return "\n".join(getattr(c, "text", "") for c in result.content)


async def run_review(month: str, server, llm=None, max_steps: int = 12) -> tuple[str, list[str]]:
    if llm is None:
        import anthropic
        llm = anthropic.AsyncAnthropic()
    calls: list[str] = []
    async with Client(server) as mcp:
        tools = to_claude_tools((await mcp.list_tools()).tools)
        messages: list[dict] = [{"role": "user", "content": f"Prepare my monthly review for {month}."}]
        for _ in range(max_steps):
            resp = await llm.messages.create(model=MODEL, max_tokens=2048, system=SYSTEM, tools=tools,
                                             messages=messages)
            content = [b.model_dump(exclude_none=True) if hasattr(b, "model_dump") else b for b in resp.content]
            messages.append({"role": "assistant", "content": content})
            uses = [b for b in content if b["type"] == "tool_use"]
            if not uses:
                return "".join(b.get("text", "") for b in content if b["type"] == "text"), calls
            results = []
            for u in uses:
                calls.append(u["name"])
                r = await mcp.call_tool(u["name"], u["input"])
                results.append({"type": "tool_result", "tool_use_id": u["id"], "content": result_text(r),
                                "is_error": bool(r.is_error)})
            messages.append({"role": "user", "content": results})
    return "Stopped: too many steps without a final answer.", calls


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month", default="2026-11")
    parser.add_argument("--stdio", action="store_true", help="launch the server as a subprocess over stdio")
    args = parser.parse_args()
    if args.stdio:
        server = StdioServerParameters(command=sys.executable, args=["-m", "bank_mcp.server"])
    else:
        from bank_mcp.server import mcp as server
    report, calls = anyio.run(run_review, args.month, server)
    print(report)
    print(f"\n---\nTools used: {', '.join(calls)}")


if __name__ == "__main__":
    main()

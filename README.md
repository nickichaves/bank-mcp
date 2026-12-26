# Bank MCP: give an AI assistant safe access to a business bank account

An [MCP](https://modelcontextprotocol.io) server that exposes a (mock) open-banking API for a small business: a café in Lisbon. It also includes an agent that uses it to write the owner's **monthly financial review**: where the money went, what changed, what looks wrong, and which subscriptions to reconsider.

Built as a portfolio project to show how I'd connect an LLM to a sensitive system: useful tools, tight scopes, and a hard line between *preparing* an action and *doing* it.

## The problem

Small business owners rarely look at their bank statements in detail. Duplicate supplier charges, unknown card payments and creeping utility bills go unnoticed for months. An AI assistant could catch them, but giving an LLM access to a bank account needs guardrails.

## What the server exposes

| Tool | Type | What it does |
|---|---|---|
| `list_accounts` | read | accounts and balances |
| `search_transactions` | read | filters by date, merchant, category and amount; **paginated** with a `total_count`, so big results don't flood the model's context |
| `spending_summary` | read | in/out by category for a month vs. the previous month |
| `find_anomalies` | read | possible duplicates, never-seen merchants, recurring bills ≥50% above their average |
| `list_subscriptions` | read | recurring same-amount payments |
| `draft_payment` | write (safe) | creates a **draft only**. No tool can execute a payment: a human approves it in the bank app |

**Design choices**
- **Read-only by default:** every read tool carries MCP `readOnlyHint` annotations, so clients like Claude Desktop can treat them differently from the one write tool.
- **Prepare, never execute:** money only moves after a human approves. The agent's prompt also forbids drafting unless explicitly asked.
- **Errors that teach:** an unknown account returns "Use list_accounts to see valid ids", so the model can recover on its own.
- **Deterministic analysis in code, judgement in the model:** `find_anomalies` does the arithmetic, and Claude decides what matters and explains it in plain language.

## Mock data

Three months of realistic transactions (rent, payroll, Delta Cafés, pastry supplier, EDP, EPAL, MEO, SaaS, daily SumUp card sales), with three planted problems in November:
1. a **duplicated** Delta Cafés charge (same amount, same day)
2. an **unknown merchant**, `XKT*GLOBALSRV 8841`, for €249
3. an **EDP electricity bill** of €412.37 against a usual ~€215

The tests check that all three are flagged, and that a normal month (October) produces **zero false alarms**.

## Run it

```bash
pip install -r requirements.txt
python -m pytest -q                                  # offline tests

export ANTHROPIC_API_KEY=...
python -m agent.review_agent --month 2026-11         # in-process
python -m agent.review_agent --month 2026-11 --stdio # over stdio, the way Claude Desktop talks to it
```

### Use it from Claude Desktop

Add this to `claude_desktop_config.json`, then restart Claude:

```json
{
  "mcpServers": {
    "mock-bank": {
      "command": "python",
      "args": ["-m", "bank_mcp.server"],
      "cwd": "/path/to/bank-mcp"
    }
  }
}
```

Then ask: *"Review my November spending and tell me if anything looks wrong."*

## Example output

_Paste the report from `python -m agent.review_agent --month 2026-11` here._

## What I'd do next

- A real open-banking connector (PSD2 AIS via an aggregator such as Tink or GoCardless Bank Account Data), with OAuth consent
- Per-user scopes and an audit log of every tool call
- Categorisation with the LLM for unknown merchants, cached so each merchant is classified once
- A weekly email digest instead of an on-demand report

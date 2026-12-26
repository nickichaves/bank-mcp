"""Deterministic mock open-banking data for a small business (a café in Lisbon).

Three months of transactions with a few planted problems an assistant should
catch: a duplicated supplier charge, an unusually large utility bill, a new
unknown merchant and a forgotten subscription.
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal


@dataclass
class Account:
    id: str
    name: str
    iban: str
    currency: str


@dataclass
class Transaction:
    id: str
    account_id: str
    date: str
    amount: str        # negative = money out
    merchant: str
    category: str
    reference: str

    def as_dict(self) -> dict:
        return asdict(self)


ACCOUNTS = [
    Account("acc_main", "Conta à Ordem - Café Aurora", "PT50 0000 0000 1234 5678 9012 3", "EUR"),
    Account("acc_savings", "Poupança - Café Aurora", "PT50 0000 0000 9876 5432 1098 7", "EUR"),
]


def _build() -> list[Transaction]:
    rng = random.Random(42)
    txs: list[Transaction] = []
    n = 0

    def add(d: date, amount: str, merchant: str, category: str, ref: str = "", acc: str = "acc_main"):
        nonlocal n
        n += 1
        txs.append(Transaction(f"tx_{n:04d}", acc, d.isoformat(), amount, merchant, category, ref))

    for month in (9, 10, 11):
        first = date(2026, month, 1)
        add(first, "-1800.00", "Imobiliária Baixa", "rent", f"Renda {month:02d}/2026")
        add(first + timedelta(days=4), "-65.90", "MEO", "telecom", "Internet + telefone")
        add(first + timedelta(days=7), "-29.99", "Software Faturação Plus", "software", "Subscrição mensal")
        add(first + timedelta(days=7), "-12.99", "Spotify Business", "software", "Música ambiente")
        add(first + timedelta(days=9), "-18.00", "Design Tool Pro", "software", "Subscrição mensal")
        elec = "-412.37" if month == 11 else f"-{rng.randint(180, 230)}.{rng.randint(10, 99)}"
        add(first + timedelta(days=12), elec, "EDP Comercial", "utilities", "Eletricidade")
        add(first + timedelta(days=14), f"-{rng.randint(40, 70)}.{rng.randint(10, 99)}", "EPAL", "utilities", "Água")
        add(first + timedelta(days=24), "-2450.00", "Salários", "payroll", "Salários equipa")
        add(first + timedelta(days=25), "-500.00", "Café Aurora Poupança", "transfer", "Transferência poupança")
        add(first + timedelta(days=25), "500.00", "Café Aurora Conta à Ordem", "transfer", "Transferência poupança",
            acc="acc_savings")
        for week in range(4):
            d = first + timedelta(days=2 + week * 7)
            add(d, f"-{rng.randint(280, 420)}.{rng.randint(10, 99)}", "Delta Cafés", "supplies", "Café em grão")
            add(d + timedelta(days=1), f"-{rng.randint(150, 260)}.{rng.randint(10, 99)}", "Pastelaria Doce Lar",
                "supplies", "Bolos e pastelaria")
            for day in range(6):
                add(d + timedelta(days=day), f"{rng.randint(380, 720)}.{rng.randint(10, 99)}", "SumUp", "sales",
                    "Vendas TPA")

    # Planted problems (all in November)
    dup = next(t for t in txs if t.merchant == "Delta Cafés" and t.date.startswith("2026-11"))
    add(date.fromisoformat(dup.date), dup.amount, "Delta Cafés", "supplies", dup.reference)  # duplicate charge
    add(date(2026, 11, 19), "-249.00", "XKT*GLOBALSRV 8841", "uncategorized", "")             # unknown merchant
    txs.sort(key=lambda t: (t.date, t.id))
    return txs


TRANSACTIONS = _build()


def to_decimal(s: str) -> Decimal:
    return Decimal(s)

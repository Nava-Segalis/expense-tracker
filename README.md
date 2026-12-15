# Expense Tracker

Self-hosted expense tracker for bank statements, credit-card statements, invoices and manual
entries. Runs in Docker; all data stays on your machine.

```bash
docker compose up --build      # API at http://localhost:8000/docs
pip install -r requirements.txt && pytest -q
```

## Design
- **Card purchases are the expense; the bank debit is a settlement** (`card_settlement`), matched
  by billing date + total (`app/matching.py`), never by period overlap.
- **Hard gates** (`app/checks.py`): lines must sum to each section's printed total; bank running
  balances must chain. Nothing is saved on failure.
- **Dedup keeps identical rows** (occurrence index) and ignores re-uploaded overlaps.
- **Sections** have their own currency; non-ILS sections are stored as `ignored`.
- **Beneficiary** (`Person`) on transactions and document lines; null = household.
- **Classifier chain** for bank lines; precedence: user rule > document line > issuer hint.
- **Parsers are plugins** (`app/parsers/base.py`).

## Status
Done: models, dedup, integrity checks, settlement matcher, bank classifier, import pipeline
(validate-then-write, auto-reconcile), generic CSV parser, `/accounts` and `/upload` API, CI.
Next: institution parsers (Excel/CSV first, OCR fallback), review screen, document matcher, reports.

**Never commit real statements.** Tests use synthetic numbers only.

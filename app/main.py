import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, SQLModel, select

from app.accounts import AccountError, DuplicateAccount, create_account, delete_account, update_account
from app.categorize import apply_rules, label_transaction
from app.checks import IntegrityError
from app.db import get_session, init_db
from app.ingest import import_statement
from app.models import Account, Rule, Transaction
from app.parsers.base import find_parser
from app.web import router as web_router

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "data/uploads"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Expense Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
app.include_router(web_router)


@app.get("/health")
def health():
    return {"ok": True}


class AccountUpdate(SQLModel):
    name: str | None = None
    last4: str | None = None
    settles_from_account_id: int | None = None


class TxUpdate(SQLModel):
    category: str | None = None
    kind: str | None = None
    beneficiary_id: int | None = None
    remember: bool = False      # also create a rule from this description


def _account_errors(e: AccountError) -> HTTPException:
    return HTTPException(409 if isinstance(e, DuplicateAccount) else 422, str(e))


@app.post("/accounts")
def post_account(account: Account, s: Session = Depends(get_session)):
    try:
        return create_account(s, account)
    except AccountError as e:
        raise _account_errors(e) from e


@app.patch("/accounts/{account_id}")
def patch_account(account_id: int, body: AccountUpdate, s: Session = Depends(get_session)):
    try:
        a = update_account(s, account_id, **body.model_dump())
    except AccountError as e:
        raise _account_errors(e) from e
    if not a:
        raise HTTPException(404, "unknown account")
    return a


@app.delete("/accounts/{account_id}")
def remove_account(account_id: int, s: Session = Depends(get_session)):
    try:
        if not delete_account(s, account_id):
            raise HTTPException(404, "unknown account")
    except AccountError as e:
        raise _account_errors(e) from e
    return {"deleted": account_id}


@app.get("/accounts")
def list_accounts(s: Session = Depends(get_session)):
    return s.exec(select(Account)).all()


@app.post("/upload")
def upload(account_id: int = Form(...), file: UploadFile = File(...), s: Session = Depends(get_session)):
    account = s.get(Account, account_id)
    if not account:
        raise HTTPException(404, "unknown account")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DIR / Path(file.filename).name
    path.write_bytes(file.file.read())
    parser = find_parser(path)
    if not parser:
        raise HTTPException(415, f"no parser for {path.suffix}")
    try:
        return import_statement(s, account, parser.parse(path), source_file=path.name)
    except (IntegrityError, ValueError) as e:
        raise HTTPException(422, str(e)) from e


@app.get("/transactions")
def transactions(needs_review: bool | None = None, uncategorized: bool | None = None,
                 s: Session = Depends(get_session)):
    q = select(Transaction).order_by(Transaction.date.desc())
    if needs_review is not None:
        q = q.where(Transaction.needs_review == needs_review)
    rows = s.exec(q).all()
    if uncategorized is not None:
        rows = [t for t in rows if (t.category is None) == uncategorized and t.kind in ("expense", "income")]
    return rows[:500]


@app.patch("/transactions/{tx_id}")
def patch_transaction(tx_id: int, body: TxUpdate, s: Session = Depends(get_session)):
    try:
        res = label_transaction(s, tx_id, **body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not res:
        raise HTTPException(404, "unknown transaction")
    return {"transaction": res[0], "also_categorised": res[1]}


@app.post("/rules")
def create_rule(rule: Rule, s: Session = Depends(get_session)):
    rule.id = None
    s.add(rule)
    s.commit()
    s.refresh(rule)
    return rule


@app.get("/rules")
def list_rules(s: Session = Depends(get_session)):
    return s.exec(select(Rule)).all()


@app.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, s: Session = Depends(get_session)):
    r = s.get(Rule, rule_id)
    if not r:
        raise HTTPException(404, "unknown rule")
    s.delete(r)
    s.commit()
    return {"deleted": rule_id}


@app.post("/rules/apply")
def apply_all_rules(s: Session = Depends(get_session)):
    return {"categorised": apply_rules(s)}

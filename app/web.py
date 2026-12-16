"""Server-rendered pages (Jinja2 + HTMX). The JSON API stays in app/main.py."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app.accounts import AccountError, create_account
from app.categorize import DEFAULT_RULES, SECTOR_MAP, label_transaction
from app.db import get_session
from app.ingest import import_statement
from app.models import EXPENSE, INCOME, Account, Transaction
from app.parsers.base import find_parser

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "data/uploads"))
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def same_origin(request: Request) -> None:
    """Stop other websites from submitting forms to this app."""
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers["host"]:
        raise HTTPException(403, "cross-site request refused")


router = APIRouter(include_in_schema=False, dependencies=[Depends(same_origin)])


def _categories(s: Session) -> list[str]:
    used = s.exec(select(Transaction.category).distinct()).all()
    return sorted({c for _, c in DEFAULT_RULES + SECTOR_MAP} | {c for c in used if c})


def _page(request: Request, s: Session, name: str, **ctx):
    accounts = s.exec(select(Account).order_by(Account.name)).all()
    ctx |= {"accounts": accounts, "names": {a.id: a.name for a in accounts}}
    return templates.TemplateResponse(request, name, ctx)


@router.get("/", response_class=HTMLResponse)
def upload_page(request: Request, s: Session = Depends(get_session)):
    return _page(request, s, "upload.html")


@router.post("/ui/accounts", response_class=HTMLResponse)
def add_account(request: Request, name: str = Form(""), kind: str = Form(...),
                last4: str = Form(""), s: Session = Depends(get_session)):
    try:
        create_account(s, Account(name=name, kind=kind, last4=last4.strip() or None))
    except AccountError as e:
        return _page(request, s, "upload.html", account_error=str(e))
    return RedirectResponse("/", 303)


@router.post("/ui/upload", response_class=HTMLResponse)
def upload(request: Request, account_id: int = Form(...), file: UploadFile = File(...),
           s: Session = Depends(get_session)):
    account = s.get(Account, account_id)
    if not account:
        raise HTTPException(404, "unknown account")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DIR / Path(file.filename).name
    path.write_bytes(file.file.read())
    parser = find_parser(path)
    if not parser:
        return _page(request, s, "upload.html", error="This file's layout was not recognised. CSV and two Isracard PDF layouts are supported.")
    try:
        parsed = parser.parse(path)
        result = import_statement(s, account, parsed, source_file=path.name)
    except ValueError as e:  # IntegrityError included
        s.rollback()
        return _page(request, s, "upload.html", error=str(e))
    checks = []
    if any(x.printed_total is not None for x in parsed.sections):
        checks.append("Lines add up to the printed totals.")
    if account.kind == "bank" and any(
            x.lines and x.lines[0].balance_after is not None for x in parsed.sections):
        checks.append("The running balance is consistent.")
    return _page(request, s, "upload.html", result=result, checks=checks, file=path.name)


def _list(request: Request, s: Session, review: bool, account_id: str = ""):
    q = select(Transaction).order_by(Transaction.date.desc(), Transaction.id.desc())
    if account_id.isdigit():
        q = q.where(Transaction.account_id == int(account_id))
    if review:
        q = q.where(Transaction.needs_review | (
            Transaction.category.is_(None) & Transaction.kind.in_([EXPENSE, INCOME])))
    rows = s.exec(q.limit(500)).all()
    return _page(request, s, "transactions.html", rows=rows, review=review,
                 account_id=account_id, categories=_categories(s))


@router.get("/review", response_class=HTMLResponse)
def review_page(request: Request, s: Session = Depends(get_session)):
    return _list(request, s, True)


@router.get("/ledger", response_class=HTMLResponse)
def ledger_page(request: Request, account_id: str = "", s: Session = Depends(get_session)):
    return _list(request, s, False, account_id)


@router.post("/ui/transactions/{tx_id}", response_class=HTMLResponse)
def save_row(request: Request, tx_id: int, category: str = Form(""), kind: str = Form(...),
             remember: bool = Form(False), s: Session = Depends(get_session)):
    try:
        res = label_transaction(s, tx_id, category=category.strip() or None, kind=kind,
                                remember=remember)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not res:
        raise HTTPException(404, "unknown transaction")
    response = _page(request, s, "row.html", t=res[0], saved=True)
    if res[1]:  # other rows changed too
        response.headers["HX-Refresh"] = "true"
    return response

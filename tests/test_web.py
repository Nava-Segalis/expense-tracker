import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app import web
from app.db import get_session
from app.main import app
from app.models import Account, Transaction

CSV = "date,description,amount,balance\n2025-01-02,<b>test shop</b>,-10,90\n"


@pytest.fixture
def ui(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)

    def session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = session
    monkeypatch.setattr(web, "UPLOAD_DIR", tmp_path)
    client = TestClient(app)
    client.post("/ui/accounts", data={"name": "Test bank", "kind": "bank"})
    with Session(engine) as s:
        yield client, s
    app.dependency_overrides.clear()


def _upload(client, s, text):
    account = s.exec(select(Account)).one()
    return client.post("/ui/upload", data={"account_id": account.id}, files={"file": ("t.csv", text)})


def test_upload_review_and_save(ui):
    client, s = ui
    assert "added 1" in _upload(client, s, CSV).text
    page = client.get("/review").text
    assert "&lt;b&gt;test shop" in page and "<b>test shop" not in page
    tx = s.exec(select(Transaction)).one()
    saved = client.post(f"/ui/transactions/{tx.id}", data={"category": "Kids", "kind": "expense"})
    assert "saved" in saved.text
    assert "Nothing needs review" in client.get("/review").text
    assert "test shop" in client.get("/ledger?account_id=").text


def test_bad_balance_imports_nothing(ui):
    client, s = ui
    page = _upload(client, s, CSV + "2025-01-03,x,-10,50\n").text
    assert "Nothing was imported" in page
    assert not s.exec(select(Transaction)).all()


def test_cross_site_post_refused(ui):
    client, _ = ui
    r = client.post("/ui/accounts", data={"name": "x", "kind": "bank"},
                    headers={"origin": "http://evil.example"})
    assert r.status_code == 403

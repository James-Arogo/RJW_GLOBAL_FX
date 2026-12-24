from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.engine import URL

from app.core.database import Base, get_db
from app.core.security import create_access_token
from main import app
from app.models import User


@pytest_asyncio.fixture
async def api_client(tmp_path):
    engine = create_async_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "test.db")),
        connect_args={"timeout": 10},
    )
    test_sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with test_sessions() as session:
        user = User(
            username="trade-tester",
            email="trade-tester@example.com",
            password_hash="unused",
            balance_kes=Decimal("10000.00"),
        )
        session.add(user)
        await session.commit()
        user_id = str(user.id)

    token = create_access_token({"sub": user_id, "username": "trade-tester"})
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client

    app.dependency_overrides.clear()
    await engine.dispose()


def trade_request(stake: float) -> dict:
    return {
        "pair": "EUR/USD",
        "direction": "long",
        "stake_kes": stake,
        "leverage": 1,
        "open_price": 1.1,
    }


@pytest.mark.asyncio
async def test_trade_creation_reserves_balance_and_rejects_insufficient_funds(api_client):
    created = await api_client.post("/api/trades/", json=trade_request(6000))
    rejected = await api_client.post("/api/trades/", json=trade_request(6000))
    trades = await api_client.get("/api/trades/")
    profile = await api_client.get("/api/auth/me")

    assert created.status_code == 201
    assert rejected.status_code == 400
    assert rejected.json()["detail"] == "Insufficient balance"
    assert len(trades.json()) == 1
    assert profile.json()["user"]["balance_kes"] == 4000


@pytest.mark.asyncio
async def test_closing_trade_credits_payout_only_once(api_client):
    created = await api_client.post("/api/trades/", json=trade_request(1000))
    trade_id = created.json()["id"]

    closed = await api_client.post(
        f"/api/trades/{trade_id}/close",
        params={"exit_price": 1.1},
    )
    repeated_close = await api_client.post(
        f"/api/trades/{trade_id}/close",
        params={"exit_price": 1.1},
    )
    profile = await api_client.get("/api/auth/me")
    trades = await api_client.get("/api/trades/")

    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    assert closed.json()["profit_kes"] == 0
    assert repeated_close.status_code == 409
    assert profile.json()["user"]["balance_kes"] == 10000
    assert len(trades.json()) == 1

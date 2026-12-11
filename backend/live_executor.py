"""Executor real que envia ordens post-only via clientes externos."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Iterable, Protocol

import httpx

from .config import SymbolFilters, get_settings
from .maker_engine import CancelIntent, MakerEngine, OrderIntent


class ExchangeClient(Protocol):
    async def place_post_only_limit(
        self,
        *,
        symbol: str,
        side: str,
        price: Decimal,
        quantity: Decimal,
    ) -> "OrderAck":
        ...

    async def cancel_order(self, *, symbol: str, order_id: str) -> None:
        ...


@dataclass
class OrderAck:
    order_id: str
    symbol: str
    side: str
    price: Decimal
    quantity: Decimal
    rank: int = 99


class LiveExecutor:
    """Processa intents usando clientes reais (REST/WS) com proteção de timeout."""

    def __init__(
        self,
        *,
        engine: MakerEngine,
        clients: Dict[str, ExchangeClient],
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self.settings = get_settings()
        self.engine = engine
        self.clients = clients
        self.loop = loop or asyncio.get_event_loop()
        self.latency_ms: Decimal = Decimal("0")

    async def process(self, actions: Iterable[OrderIntent | CancelIntent]) -> None:
        tasks = [self._handle_action(action) for action in actions]
        if not tasks:
            return
        await asyncio.gather(*tasks, return_exceptions=False)

    async def _handle_action(self, action: OrderIntent | CancelIntent) -> None:
        if isinstance(action, CancelIntent):
            await self._cancel_order(action)
            return
        client = self._client_for(action.symbol)
        if client is None:
            return
        start = self.loop.time()
        ack = await asyncio.wait_for(
            client.place_post_only_limit(
                symbol=action.symbol,
                side=action.side,
                price=action.price,
                quantity=action.quantity,
            ),
            timeout=self.settings.execution_timeout_ms / 1000,
        )
        self.engine.on_order_ack(ack.order_id, action, ack.rank)
        latency = (self.loop.time() - start) * 1000
        self.latency_ms = Decimal(str(latency))

    async def _cancel_order(self, action: CancelIntent) -> None:
        order = self.engine.active_orders.get(action.order_id)
        if order is None:
            return
        client = self._client_for(order.symbol)
        if client is None:
            return
        await asyncio.wait_for(
            client.cancel_order(symbol=order.symbol, order_id=order.order_id),
            timeout=self.settings.execution_timeout_ms / 1000,
        )

    def _client_for(self, symbol: str) -> ExchangeClient | None:
        filters: SymbolFilters | None = self.settings.symbol_filters.get(symbol)
        if not filters:
            return None
        return self.clients.get(filters.execution_route)

    # Métodos para integrações externas notificarem fills reais -----------------
    def handle_fill(
        self,
        *,
        order_id: str,
        symbol: str,
        side: str,
        price: Decimal,
        quantity: Decimal,
        fee_paid: Decimal,
        pnl: Decimal,
        taker: bool = False,
    ) -> None:
        self.engine.on_fill(
            order_id=order_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            fee_paid=fee_paid,
            pnl=pnl,
        )
        if taker:
            self.engine.on_taker_execution(order_id)


class BinanceClient:
    def __init__(self, api_key: str, api_secret: str, base_url: str) -> None:
        self.api_key = api_key
        self.api_secret = api_secret.encode()
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(base_url=self.base_url, timeout=5.0)

    async def place_post_only_limit(
        self,
        *,
        symbol: str,
        side: str,
        price: Decimal,
        quantity: Decimal,
    ) -> OrderAck:
        params = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "LIMIT",
            "timeInForce": "GTX",  # Post-only
            "quantity": format(quantity, "f"),
            "price": format(price, "f"),
            "recvWindow": 5000,
            "timestamp": int(time.time() * 1000),
        }
        params["signature"] = self._sign(params)
        resp = await self.client.post(
            "/api/v3/order",
            headers={"X-MBX-APIKEY": self.api_key},
            params=params,
        )
        resp.raise_for_status()
        data = resp.json()
        return OrderAck(
            order_id=str(data["orderId"]),
            symbol=symbol,
            side=side,
            price=price,
            quantity=quantity,
            rank=1,
        )

    async def cancel_order(self, *, symbol: str, order_id: str) -> None:
        params = {
            "symbol": symbol,
            "orderId": order_id,
            "timestamp": int(time.time() * 1000),
        }
        params["signature"] = self._sign(params)
        resp = await self.client.delete(
            "/api/v3/order",
            headers={"X-MBX-APIKEY": self.api_key},
            params=params,
        )
        resp.raise_for_status()

    def _sign(self, params: Dict[str, object]) -> str:
        query = httpx.QueryParams(params).encode()
        return hmac.new(self.api_secret, query, hashlib.sha256).hexdigest()


class BybitClient:
    def __init__(self, api_key: str, api_secret: str, base_url: str, category: str) -> None:
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url.rstrip("/")
        self.category = category
        self.client = httpx.AsyncClient(base_url=self.base_url, timeout=5.0)

    async def place_post_only_limit(
        self,
        *,
        symbol: str,
        side: str,
        price: Decimal,
        quantity: Decimal,
    ) -> OrderAck:
        body = {
            "symbol": symbol,
            "side": side.upper(),
            "orderType": "Limit",
            "qty": format(quantity, "f"),
            "price": format(price, "f"),
            "timeInForce": "PostOnly",
            "category": self.category,
            "orderLinkId": f"mm-{int(time.time() * 1e6)}",
        }
        headers = self._sign(body)
        resp = await self.client.post("/v5/order/create", json=body, headers=headers)
        resp.raise_for_status()
        data = resp.json()["result"]
        return OrderAck(
            order_id=str(data["orderId"]),
            symbol=symbol,
            side=side,
            price=price,
            quantity=quantity,
            rank=1,
        )

    async def cancel_order(self, *, symbol: str, order_id: str) -> None:
        body = {
            "symbol": symbol,
            "orderId": order_id,
            "category": self.category,
        }
        headers = self._sign(body)
        resp = await self.client.post("/v5/order/cancel", json=body, headers=headers)
        resp.raise_for_status()

    def _sign(self, body: Dict[str, object]) -> Dict[str, str]:
        timestamp = str(int(time.time() * 1000))
        recv_window = "5000"
        payload = timestamp + self.api_key + recv_window + json.dumps(body)
        signature = hmac.new(
            self.api_secret.encode(), payload.encode(), hashlib.sha256
        ).hexdigest()
        return {
            "X-BAPI-API-KEY": self.api_key,
            "X-BAPI-SIGN": signature,
            "X-BAPI-SIGN-TYPE": "2",
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": recv_window,
        }

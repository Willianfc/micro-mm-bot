"""Bridge para consumir orderbooks existentes sem abrir novas conexões."""
from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable, Dict, Optional

import redis.asyncio as aioredis

from .config import SymbolFilters, get_settings


@dataclass(slots=True)
class OrderbookSnapshot:
    symbol: str
    best_bid: Decimal
    best_ask: Decimal
    bid_qty: Decimal
    ask_qty: Decimal
    updated_at_ms: int
    metadata: SymbolFilters

    @property
    def mid_price(self) -> Decimal:
        return (self.best_bid + self.best_ask) / Decimal("2")

    @property
    def spread_pct(self) -> Decimal:
        mid = self.mid_price
        if mid == 0:
            return Decimal("0")
        return (self.best_ask - self.best_bid) / mid

    def has_sufficient_depth(self, order_notional: Decimal, depth_multiplier: Decimal) -> bool:
        return (
            self.bid_qty * self.best_bid >= order_notional * depth_multiplier
            and self.ask_qty * self.best_ask >= order_notional * depth_multiplier
        )

    def is_stale(self, max_age_ms: int, now_ms: int) -> bool:
        return now_ms - self.updated_at_ms > max_age_ms


class OrderbookBridge:
    """Mantém snapshots locais consumindo um feed existente."""

    def __init__(
        self,
        register_consumer: Optional[Callable[[Callable[[dict], None]], None]] = None,
        redis_channel: Optional[str] = None,
    ) -> None:
        self.settings = get_settings()
        self._books: Dict[str, OrderbookSnapshot] = {}
        self._register_consumer = register_consumer
        self._redis_channel = redis_channel
        self._redis: Optional[aioredis.Redis] = None
        self._redis_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        if self._register_consumer:
            self._register_consumer(self._handle_feed_message)
        if self._redis_channel:
            self._redis = aioredis.from_url(
                self.settings.redis_url, decode_responses=True
            )
            loop = asyncio.get_running_loop()
            self._redis_task = loop.create_task(
                self._redis_listener(self._redis_channel)
            )

    async def close(self) -> None:
        if self._redis_task:
            self._redis_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._redis_task
            self._redis_task = None
        if self._redis:
            await self._redis.close()
            self._redis = None

    def _handle_feed_message(self, payload: dict) -> None:
        symbol = payload.get("symbol")
        if symbol is None or symbol not in self.settings.symbol_filters:
            return
        metadata = self.settings.symbol_filters[symbol]
        try:
            best_bid = Decimal(str(payload["best_bid"]))
            best_ask = Decimal(str(payload["best_ask"]))
            bid_qty = Decimal(str(payload.get("bid_qty", "0")))
            ask_qty = Decimal(str(payload.get("ask_qty", "0")))
        except (KeyError, InvalidOperation):
            return

        now_ms = payload.get("ts", int(datetime.now(tz=timezone.utc).timestamp() * 1000))
        snapshot = OrderbookSnapshot(
            symbol=symbol,
            best_bid=best_bid,
            best_ask=best_ask,
            bid_qty=bid_qty,
            ask_qty=ask_qty,
            updated_at_ms=now_ms,
            metadata=metadata,
        )
        self._books[symbol] = snapshot

    async def _redis_listener(self, channel: str) -> None:
        assert self._redis is not None
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(channel)
        print(f"[ORDERBOOK_BRIDGE] Subscribed to Redis channel: {channel}")
        try:
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    payload = json.loads(message.get("data", ""))
                    print(f"[ORDERBOOK_BRIDGE] Received: {payload.get('symbol')}")
                except json.JSONDecodeError:
                    continue
                self._handle_feed_message(payload)
        finally:
            await pubsub.unsubscribe(channel)

    def get_snapshot(self, symbol: str) -> Optional[OrderbookSnapshot]:
        return self._books.get(symbol)

    def iter_fresh(self) -> Dict[str, OrderbookSnapshot]:
        now_ms = int(datetime.now(tz=timezone.utc).timestamp() * 1000)
        fresh: Dict[str, OrderbookSnapshot] = {}
        for symbol, snapshot in self._books.items():
            if not snapshot.is_stale(self.settings.max_book_age_ms, now_ms):
                fresh[symbol] = snapshot
        return fresh

    def depth_ok(self, symbol: str) -> bool:
        snapshot = self._books.get(symbol)
        if snapshot is None:
            return False
        return snapshot.has_sufficient_depth(
            order_notional=self.settings.base_order_size_usd,
            depth_multiplier=self.settings.depth_multiplier,
        )

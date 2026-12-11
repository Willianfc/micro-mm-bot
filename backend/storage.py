"""Camada de persistência usando Redis + SQLite para ordens e inventário."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Optional

import redis

from .config import get_settings
from .maker_engine import ManagedOrder


def _to_decimal(value: Optional[str]) -> Decimal:
    if value is None:
        return Decimal("0")
    return Decimal(value)


class Storage:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.client = redis.Redis.from_url(
            self.settings.redis_url, decode_responses=True
        )
        self.sqlite_conn = sqlite3.connect(
            self.settings.sqlite_path,
            check_same_thread=False,
        )
        self.sqlite_conn.execute("PRAGMA journal_mode=WAL;")
        self._prepare_sqlite()

    # ------------------------------------------------------------------
    # Inventory helpers
    def get_inventory_qty(self, symbol: str) -> Decimal:
        key = self._inventory_key(symbol)
        return _to_decimal(self.client.hget(key, "qty"))

    def get_inventory_cost(self, symbol: str) -> Decimal:
        key = self._inventory_key(symbol)
        return _to_decimal(self.client.hget(key, "cost"))

    def get_inventory_value(self, symbol: str) -> Decimal:
        key = self._inventory_key(symbol)
        qty = _to_decimal(self.client.hget(key, "qty"))
        mark = _to_decimal(self.client.hget(key, "mark"))
        return (qty * mark).copy_abs()

    def get_total_inventory_value(self) -> Decimal:
        total = Decimal("0")
        for symbol in self.settings.symbol_filters.keys():
            total += self.get_inventory_value(symbol)
        return total

    def update_inventory(
        self,
        *,
        symbol: str,
        base_delta: Decimal,
        mark_price: Decimal,
        cost_delta: Decimal = Decimal("0"),
    ) -> None:
        key = self._inventory_key(symbol)
        qty = _to_decimal(self.client.hget(key, "qty")) + base_delta
        cost = _to_decimal(self.client.hget(key, "cost")) + cost_delta
        if qty <= 0:
            qty = Decimal("0")
            cost = Decimal("0")
        self.client.hset(
            key,
            mapping={"qty": str(qty), "mark": str(mark_price), "cost": str(cost)},
        )
        self._log_inventory(symbol=symbol, qty=qty, mark=mark_price)

    # ------------------------------------------------------------------
    # Orders helpers
    def register_order(self, order: ManagedOrder) -> None:
        key = self._order_key(order.order_id)
        payload: Dict[str, str] = {
            "symbol": order.symbol,
            "side": order.side,
            "price": str(order.price),
            "quantity": str(order.quantity),
            "placed_at_ms": str(order.placed_at_ms),
            "mode": order.mode,
        }
        self.client.hset(key, mapping=payload)
        self.client.expire(key, 86400)

    def remove_order(self, order_id: str) -> None:
        self.client.delete(self._order_key(order_id))

    # ------------------------------------------------------------------
    # Fills / PnL
    def record_fill(
        self,
        *,
        order_id: str,
        symbol: str,
        side: str,
        quantity: Decimal,
        price: Decimal,
        fee_paid: Decimal,
        pnl: Decimal,
        mode: str | None = None,
    ) -> None:
        sign = Decimal("1") if side == "buy" else Decimal("-1")
        cost_delta: Decimal
        if side == "buy":
            cost_delta = price * quantity + fee_paid
        else:
            qty = self.get_inventory_qty(symbol)
            cost = self.get_inventory_cost(symbol)
            unit_cost = cost / qty if qty > 0 else price
            cost_delta = -(unit_cost * quantity)
        self.update_inventory(
            symbol=symbol,
            base_delta=sign * quantity,
            mark_price=price,
            cost_delta=cost_delta,
        )
        key = self._pnl_key()
        total_pnl = _to_decimal(self.client.get(key)) + pnl
        self.client.set(key, str(total_pnl))
        self.remove_order(order_id)
        entry = {
            "order_id": order_id,
            "symbol": symbol,
            "side": side,
            "quantity": str(quantity),
            "price": str(price),
            "fee": str(fee_paid),
            "pnl": str(pnl),
            "mode": mode or self.settings.mode,
        }
        self.client.lpush(self._fills_key(), json.dumps(entry))
        self.client.ltrim(self._fills_key(), 0, self.settings.max_recent_fills - 1)
        self._log_fill(entry)

    def get_recent_fills(self) -> list[dict]:
        items = self.client.lrange(self._fills_key(), 0, self.settings.max_recent_fills - 1)
        out = []
        for item in items:
            try:
                out.append(json.loads(item))
            except json.JSONDecodeError:
                continue
        return out

    def record_safety_trip(self, pnl: Decimal) -> None:
        key = self._safety_key()
        self.client.incr(key)
        self.client.lpush(
            f"{key}:events",
            json.dumps({"pnl": str(pnl)}),
        )
        self.client.ltrim(f"{key}:events", 0, 20)
        self._log_safety_event(pnl)

    def get_safety_trips(self) -> int:
        raw = self.client.get(self._safety_key())
        return int(raw) if raw else 0

    def get_total_pnl(self) -> Decimal:
        return _to_decimal(self.client.get(self._pnl_key()))

    def get_fill_count(self) -> int:
        return self.client.llen(self._fills_key())

    def strategy_summary(self) -> Dict[str, str]:
        return {
            "mode": self.settings.mode,
            "fills": str(self.get_fill_count()),
            "pnl": str(self.get_total_pnl()),
            "inventory_value": str(self.get_total_inventory_value()),
        }

    # ------------------------------------------------------------------
    def _inventory_key(self, symbol: str) -> str:
        return f"{self.settings.redis_prefix}:inventory:{symbol}"

    def _order_key(self, order_id: str) -> str:
        return f"{self.settings.redis_prefix}:order:{order_id}"

    def _pnl_key(self) -> str:
        return f"{self.settings.redis_prefix}:pnl"

    def _fills_key(self) -> str:
        return f"{self.settings.redis_prefix}:fills"

    def _safety_key(self) -> str:
        return f"{self.settings.redis_prefix}:safety_trips"

    # ------------------------------------------------------------------
    # SQLite helpers
    def _prepare_sqlite(self) -> None:
        cursor = self.sqlite_conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS fills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                order_id TEXT,
                symbol TEXT,
                side TEXT,
                quantity TEXT,
                price TEXT,
                fee TEXT,
                pnl TEXT,
                mode TEXT DEFAULT 'spread'
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                symbol TEXT,
                qty TEXT,
                mark TEXT
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS safety_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                pnl TEXT
            )
            """
        )
        self.sqlite_conn.commit()
        cursor.execute("PRAGMA table_info(fills)")
        existing = [row[1] for row in cursor.fetchall()]
        if "mode" not in existing:
            cursor.execute("ALTER TABLE fills ADD COLUMN mode TEXT DEFAULT 'spread'")
            self.sqlite_conn.commit()

    def _now_ts(self) -> int:
        return int(datetime.now(tz=timezone.utc).timestamp())

    def _log_fill(self, entry: Dict[str, str]) -> None:
        try:
            self.sqlite_conn.execute(
                "INSERT INTO fills (ts, order_id, symbol, side, quantity, price, fee, pnl, mode) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    self._now_ts(),
                    entry.get("order_id"),
                    entry.get("symbol"),
                    entry.get("side"),
                    entry.get("quantity"),
                    entry.get("price"),
                    entry.get("fee"),
                    entry.get("pnl"),
                    entry.get("mode"),
                ),
            )
            self.sqlite_conn.commit()
        except sqlite3.Error as exc:
            print(f"[STORAGE] sqlite fill error: {exc}")

    def _log_inventory(self, *, symbol: str, qty: Decimal, mark: Decimal) -> None:
        try:
            self.sqlite_conn.execute(
                "INSERT INTO inventory_snapshots (ts, symbol, qty, mark) VALUES (?, ?, ?, ?)",
                (self._now_ts(), symbol, str(qty), str(mark)),
            )
            self.sqlite_conn.commit()
        except sqlite3.Error as exc:
            print(f"[STORAGE] sqlite inventory error: {exc}")

    def _log_safety_event(self, pnl: Decimal) -> None:
        try:
            self.sqlite_conn.execute(
                "INSERT INTO safety_events (ts, pnl) VALUES (?, ?)",
                (self._now_ts(), str(pnl)),
            )
            self.sqlite_conn.commit()
        except sqlite3.Error as exc:
            print(f"[STORAGE] sqlite safety error: {exc}")

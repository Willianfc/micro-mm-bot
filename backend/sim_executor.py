"""Executor em modo simulado para testar o MakerEngine sem exchanges reais."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Iterable

from .config import get_settings
from .maker_engine import CancelIntent, MakerEngine, OrderIntent
from .orderbook_bridge import OrderbookBridge
from .storage import Storage


class SimExecutor:
    def __init__(self, engine: MakerEngine, bridge: OrderbookBridge, storage: Storage):
        self.settings = get_settings()
        self.engine = engine
        self.bridge = bridge
        self.storage = storage
        self.latency_ms: Decimal = Decimal("0")

    async def process(self, actions: Iterable[OrderIntent | CancelIntent]) -> None:
        self._process_market_fills()
        total_latency = Decimal("0")
        orders = 0
        for action in actions:
            if isinstance(action, CancelIntent):
                self._handle_cancel(action.order_id)
                continue
            snapshot = self.bridge.get_snapshot(action.symbol)
            if snapshot is None:
                continue
            if self._has_active_order(action.symbol, action.side):
                continue
            order_id = self._next_id(action.symbol)
            self.engine.on_order_ack(order_id, action, rank=1)
            orders += 1
            total_latency += Decimal(str(self.settings.scan_interval_ms))
        if orders:
            self.latency_ms = total_latency / Decimal(orders)

    def _handle_cancel(self, order_id: str) -> None:
        self.engine.active_orders.pop(order_id, None)
        if self.storage:
            self.storage.remove_order(order_id)

    def _has_active_order(self, symbol: str, side: str) -> bool:
        return any(
            order.symbol == symbol and order.side == side
            for order in self.engine.active_orders.values()
        )

    def _process_market_fills(self) -> None:
        for order in list(self.engine.active_orders.values()):
            snapshot = self.bridge.get_snapshot(order.symbol)
            if snapshot is None:
                continue
            if order.side == "buy":
                if snapshot.best_ask > order.price:
                    continue
                fee = order.price * order.quantity * self.settings.maker_fee_pct
                pnl = Decimal("0")
            else:
                if snapshot.best_bid < order.price:
                    continue
                qty = self.storage.get_inventory_qty(order.symbol)
                if qty <= 0:
                    continue
                cost = self.storage.get_inventory_cost(order.symbol)
                unit_cost = cost / qty if qty > 0 else order.price
                fee = order.price * order.quantity * self.settings.maker_fee_pct
                pnl = (order.price * order.quantity) - fee - (unit_cost * order.quantity)
            self.engine.on_fill(
                order_id=order.order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                price=order.price,
                fee_paid=fee,
                pnl=pnl,
                mode=order.mode,
            )

    @staticmethod
    def _next_id(symbol: str) -> str:
        return f"sim-{symbol}-{uuid.uuid4().hex[:8]}"

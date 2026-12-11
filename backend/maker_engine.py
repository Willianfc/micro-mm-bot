"""Motor de market making/dust com regras de execução."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN, ROUND_UP
from typing import Dict, List, Literal

from .config import SymbolFilters, get_settings
from .orderbook_bridge import OrderbookBridge, OrderbookSnapshot


Side = Literal["buy", "sell"]


@dataclass(slots=True)
class OrderIntent:
    symbol: str
    side: Side
    price: Decimal
    quantity: Decimal
    mode: Literal["spread", "dust"]
    post_only: bool = True
    reason: str = ""


@dataclass(slots=True)
class CancelIntent:
    order_id: str
    symbol: str
    reason: str


@dataclass(slots=True)
class ManagedOrder:
    order_id: str
    symbol: str
    side: Side
    price: Decimal
    quantity: Decimal
    placed_at_ms: int
    top_rank: int
    mode: Literal["spread", "dust"]


class MakerEngine:
    """Processa snapshots e emite intents de ordens/cancelamentos."""

    def __init__(self, bridge: OrderbookBridge, storage=None):
        self.settings = get_settings()
        self.bridge = bridge
        self.storage = storage
        self.active_orders: Dict[str, ManagedOrder] = {}
        self.pending_actions: List[OrderIntent | CancelIntent] = []
        self.halted = False

    # ------------------------------------------------------------------
    # Safety Switch
    def safety_switch(self, realized_pnl: Decimal) -> bool:
        """Desliga o bot se perda for maior que o threshold."""
        if realized_pnl <= -self.settings.safety_switch_threshold and not self.halted:
            self.halted = True
            if self.storage:
                self.storage.record_safety_trip(realized_pnl)
        return self.halted

    # ------------------------------------------------------------------
    async def scan(self) -> List[OrderIntent | CancelIntent]:
        if self.halted:
            return []

        snapshots = self.bridge.iter_fresh()
        self.pending_actions = []
        for symbol, snapshot in snapshots.items():
            if not self.bridge.depth_ok(symbol):
                continue
            if not self._inventory_ok(symbol):
                # Só desovar inventário
                self._plan_inventory_reduction(snapshot)
                continue
            self._plan_symbol(snapshot)

        self._apply_chase_logic()
        return self.pending_actions

    # ------------------------------------------------------------------
    def _plan_symbol(self, snapshot: OrderbookSnapshot) -> None:
        filters = snapshot.metadata
        qty = self._order_size(snapshot, filters)
        if qty <= 0:
            return

        buy_price = self._adjust_price(snapshot.best_bid, filters, direction=-1)
        sell_price = self._adjust_price(snapshot.best_ask, filters, direction=1)

        if buy_price <= 0 or sell_price <= 0:
            return

        net_edge = self._net_edge(buy_price, sell_price)
        if net_edge < self.settings.min_net_edge_pct:
            return

        if self.settings.mode == "spread":
            target_sell = self._target_sell_price(buy_price, qty, filters)
            sell_price = max(sell_price, target_sell)
        else:  # dust
            # converter lucro em base asset: alvo = best_ask ajustado
            sell_price = self._dust_target_price(buy_price, sell_price, filters)

        self.pending_actions.append(
            OrderIntent(
                symbol=snapshot.symbol,
                side="buy",
                price=buy_price,
                quantity=qty,
                mode=self.settings.mode,
                reason="enter-book-bid",
            )
        )
        self.pending_actions.append(
            OrderIntent(
                symbol=snapshot.symbol,
                side="sell",
                price=sell_price,
                quantity=qty,
                mode=self.settings.mode,
                reason="enter-book-ask",
            )
        )

    def _plan_inventory_reduction(self, snapshot: OrderbookSnapshot) -> None:
        if self.storage is None:
            return
        qty = self.storage.get_inventory_qty(snapshot.symbol)
        if qty <= 0:
            return
        filters = snapshot.metadata
        sell_price = self._adjust_price(snapshot.best_ask, filters, direction=1)
        qty = self._quantize_qty(qty, filters, snapshot.best_ask)
        if qty <= 0:
            return
        self.pending_actions.append(
            OrderIntent(
                symbol=snapshot.symbol,
                side="sell",
                price=sell_price,
                quantity=qty,
                mode="spread",
                reason="inventory-trim",
            )
        )

    # ------------------------------------------------------------------
    def _net_edge(self, bid: Decimal, ask: Decimal) -> Decimal:
        if bid <= 0 or ask <= 0:
            return Decimal("0")
        spread_pct = (ask - bid) / ((ask + bid) / Decimal("2"))
        fees = self.settings.maker_fee_pct * Decimal("2")
        return spread_pct - fees - self.settings.safety_margin_pct

    def _target_sell_price(
        self, buy_price: Decimal, qty: Decimal, filters: SymbolFilters
    ) -> Decimal:
        fee = self.settings.maker_fee_pct
        numerator = (buy_price * qty) + (buy_price * qty * fee) + Decimal("0.01")
        denominator = qty * (Decimal("1") - fee)
        target = numerator / denominator
        return self._quantize_price_up(target, filters)

    def _dust_target_price(
        self, buy_price: Decimal, current_sell: Decimal, filters: SymbolFilters
    ) -> Decimal:
        edge = current_sell - buy_price
        if edge <= 0:
            return current_sell
        bonus = edge / buy_price
        adjusted = current_sell + (bonus * Decimal("0.1"))
        return self._quantize_price(adjusted, filters)

    def _order_size(self, snapshot: OrderbookSnapshot, filters: SymbolFilters) -> Decimal:
        qty = self.settings.base_order_size_usd / snapshot.mid_price
        return self._quantize_qty(qty, filters, snapshot.mid_price)

    def _adjust_price(
        self, price: Decimal, filters: SymbolFilters, direction: int
    ) -> Decimal:
        tick = filters.tick_size
        if direction < 0:
            return self._quantize_price(price - tick, filters)
        return self._quantize_price(price + tick, filters)

    def _quantize_price(self, price: Decimal, filters: SymbolFilters) -> Decimal:
        tick = filters.tick_size
        return (price / tick).to_integral_value(rounding=ROUND_DOWN) * tick

    def _quantize_price_up(self, price: Decimal, filters: SymbolFilters) -> Decimal:
        tick = filters.tick_size
        return (price / tick).to_integral_value(rounding=ROUND_UP) * tick

    def _quantize_qty(
        self, qty: Decimal, filters: SymbolFilters, reference_price: Decimal
    ) -> Decimal:
        step = filters.step_size
        q = (qty / step).to_integral_value(rounding=ROUND_DOWN) * step
        if q < filters.min_qty:
            return Decimal("0")
        notional = q * reference_price
        if notional < filters.min_notional:
            return Decimal("0")
        return q

    # ------------------------------------------------------------------
    def _inventory_ok(self, symbol: str) -> bool:
        if self.storage is None:
            return True
        inv = self.storage.get_inventory_value(symbol)
        return inv < self.settings.max_inventory_value

    def on_order_ack(self, order_id: str, intent: OrderIntent, rank: int) -> None:
        managed = ManagedOrder(
            order_id=order_id,
            symbol=intent.symbol,
            side=intent.side,
            price=intent.price,
            quantity=intent.quantity,
            placed_at_ms=self._now_ms(),
            top_rank=rank,
            mode=intent.mode,
        )
        self.active_orders[order_id] = managed
        if self.storage:
            self.storage.register_order(managed)

    def on_fill(
        self,
        *,
        order_id: str,
        symbol: str,
        side: Side,
        quantity: Decimal,
        price: Decimal,
        fee_paid: Decimal,
        pnl: Decimal,
        mode: str | None = None,
    ) -> None:
        if self.storage:
            self.storage.record_fill(
                order_id=order_id,
                symbol=symbol,
                side=side,
                quantity=quantity,
                price=price,
                fee_paid=fee_paid,
                pnl=pnl,
                mode=mode,
            )
        self.active_orders.pop(order_id, None)
        self.safety_switch(pnl)

    def on_taker_execution(self, order_id: str) -> None:
        if order_id in self.active_orders:
            self.pending_actions.append(
                CancelIntent(
                    order_id=order_id,
                    symbol=self.active_orders[order_id].symbol,
                    reason="post-only-violation",
                )
            )

    def _apply_chase_logic(self) -> None:
        now_ms = self._now_ms()
        for order in list(self.active_orders.values()):
            elapsed = now_ms - order.placed_at_ms
            if elapsed < self.settings.chase_timeout_ms:
                continue
            if order.top_rank <= self.settings.chase_depth_level:
                continue
            self.pending_actions.append(
                CancelIntent(
                    order_id=order.order_id,
                    symbol=order.symbol,
                    reason="chase-timeout",
                )
            )
            self.active_orders.pop(order.order_id, None)

    @staticmethod
    def _now_ms() -> int:
        return int(datetime.now(tz=timezone.utc).timestamp() * 1000)

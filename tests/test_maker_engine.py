from decimal import Decimal

import pytest

from micro_mm_bot.backend.config import SymbolFilters, get_settings
from micro_mm_bot.backend.maker_engine import MakerEngine
from micro_mm_bot.backend.orderbook_bridge import OrderbookSnapshot


class DummyBridge:
    def iter_fresh(self):
        return {}

    def depth_ok(self, symbol: str) -> bool:
        return True


class DummyStorage:
    def __init__(self):
        self.safety_trips = 0

    def record_safety_trip(self, pnl: Decimal) -> None:
        self.safety_trips += 1

    def get_inventory_value(self, symbol: str) -> Decimal:
        return Decimal("0")


@pytest.fixture(autouse=True)
def reset_settings():
    settings = get_settings()
    mode = settings.mode
    yield
    settings.mode = mode


def _snapshot(filters: SymbolFilters) -> OrderbookSnapshot:
    return OrderbookSnapshot(
        symbol=filters.symbol,
        best_bid=Decimal("100"),
        best_ask=Decimal("100.2"),
        bid_qty=Decimal("10"),
        ask_qty=Decimal("10"),
        updated_at_ms=0,
        metadata=filters,
    )


def test_target_sell_price_respects_formula():
    settings = get_settings()
    filters = settings.symbol_filters["BTCUSDT"]
    engine = MakerEngine(bridge=DummyBridge(), storage=DummyStorage())
    qty = Decimal("0.01")
    buy_price = Decimal("100")
    target = engine._target_sell_price(buy_price, qty, filters)
    fee = settings.maker_fee_pct
    numerator = (buy_price * qty) + (buy_price * qty * fee) + Decimal("0.01")
    denominator = qty * (Decimal("1") - fee)
    expected = numerator / denominator
    assert target >= expected.quantize(filters.tick_size)


def test_safety_switch_records_trip():
    engine = MakerEngine(bridge=DummyBridge(), storage=DummyStorage())
    assert engine.safety_switch(Decimal("-0.20")) is True
    assert engine.halted is True
    assert engine.storage.safety_trips == 1  # type: ignore[attr-defined]


def test_dust_mode_adjusts_price():
    settings = get_settings()
    settings.mode = "dust"
    filters = settings.symbol_filters["BTCUSDT"]
    engine = MakerEngine(bridge=DummyBridge(), storage=DummyStorage())
    buy_price = Decimal("100")
    sell_price = Decimal("100.2")
    adjusted = engine._dust_target_price(buy_price, sell_price, filters)
    assert adjusted >= sell_price

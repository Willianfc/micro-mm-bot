"""Configuração base do Micro Market Making Bot."""
from __future__ import annotations

from decimal import Decimal, getcontext
from functools import lru_cache
from pathlib import Path
from typing import Dict, Literal, Optional

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings


getcontext().prec = 28


class SymbolFilters(BaseModel):
    symbol: str
    base_asset: str
    quote_asset: str
    tick_size: Decimal
    step_size: Decimal
    min_qty: Decimal
    min_notional: Decimal
    execution_route: str = Field(default="binance_spot")


class _Settings(BaseSettings):
    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=6080)
    ws_path: str = Field(default="/ws/stream")
    simulation_mode: bool = Field(default=True)
    execution_timeout_ms: int = Field(default=1200)

    # Execução / fees / modos
    scan_interval_ms: int = Field(default=50)
    base_order_size_usd: Decimal = Field(default=Decimal("10"))
    min_net_edge_pct: Decimal = Field(default=Decimal("0.001"))
    maker_fee_pct: Decimal = Field(default=Decimal("0.0002"))
    taker_fee_pct: Decimal = Field(default=Decimal("0.0004"))
    safety_margin_pct: Decimal = Field(default=Decimal("0.0001"))
    min_profit_usd: Decimal = Field(default=Decimal("0.001"))
    mode: Literal["spread", "dust"] = Field(default="spread")

    # Inventário e proteção
    max_inventory_value: Decimal = Field(default=Decimal("50"))
    safety_switch_threshold: Decimal = Field(default=Decimal("0.10"))

    # Liquidez e chase
    depth_multiplier: Decimal = Field(default=Decimal("5"))
    max_book_age_ms: int = Field(default=800)
    chase_timeout_ms: int = Field(default=300)
    chase_depth_level: int = Field(default=2)

    # Dados de exchange
    symbol_filters: Dict[str, SymbolFilters] = Field(default_factory=dict)

    # Storage / Redis
    redis_url: str = Field(default="redis://localhost:6379/0")
    redis_prefix: str = Field(default="micro_mm")
    redis_orderbook_channel: str = Field(default="orderbook:best_quotes")
    sqlite_path: Path = Field(
        default=Path(__file__).resolve().parent / "micro_mm.sqlite"
    )

    # Paths auxiliares
    exchange_metadata_path: Path = Field(
        default=Path(__file__).resolve().parent / "symbols.json"
    )

    # Telemetria
    max_recent_fills: int = Field(default=20)

    # Credenciais / execution routes
    binance_api_key: Optional[str] = Field(default=None, env="BINANCE_API_KEY")
    binance_api_secret: Optional[str] = Field(default=None, env="BINANCE_API_SECRET")
    binance_rest_url: str = Field(default="https://api.binance.com")
    bybit_api_key: Optional[str] = Field(default=None, env="BYBIT_API_KEY")
    bybit_api_secret: Optional[str] = Field(default=None, env="BYBIT_API_SECRET")
    bybit_rest_url: str = Field(default="https://api.bybit.com")
    bybit_category: Literal["spot", "linear"] = Field(default="spot")

    class Config:
        arbitrary_types_allowed = True
        env_file = None


def _default_symbol_filters() -> Dict[str, SymbolFilters]:
    return {
        "BTCUSDT": SymbolFilters(
            symbol="BTCUSDT",
            base_asset="BTC",
            quote_asset="USDT",
            tick_size=Decimal("0.10"),
            step_size=Decimal("0.0001"),
            min_qty=Decimal("0.0005"),
            min_notional=Decimal("5"),
        ),
        "ETHUSDT": SymbolFilters(
            symbol="ETHUSDT",
            base_asset="ETH",
            quote_asset="USDT",
            tick_size=Decimal("0.05"),
            step_size=Decimal("0.001"),
            min_qty=Decimal("0.005"),
            min_notional=Decimal("5"),
        ),
        "SOLUSDT": SymbolFilters(
            symbol="SOLUSDT",
            base_asset="SOL",
            quote_asset="USDT",
            tick_size=Decimal("0.001"),
            step_size=Decimal("0.01"),
            min_qty=Decimal("0.1"),
            min_notional=Decimal("5"),
        ),
        "BNBUSDT": SymbolFilters(
            symbol="BNBUSDT",
            base_asset="BNB",
            quote_asset="USDT",
            tick_size=Decimal("0.01"),
            step_size=Decimal("0.001"),
            min_qty=Decimal("0.01"),
            min_notional=Decimal("5"),
        ),
        "XRPUSDT": SymbolFilters(
            symbol="XRPUSDT",
            base_asset="XRP",
            quote_asset="USDT",
            tick_size=Decimal("0.0001"),
            step_size=Decimal("1"),
            min_qty=Decimal("10"),
            min_notional=Decimal("5"),
        ),
        "ADAUSDT": SymbolFilters(
            symbol="ADAUSDT",
            base_asset="ADA",
            quote_asset="USDT",
            tick_size=Decimal("0.0001"),
            step_size=Decimal("0.1"),
            min_qty=Decimal("10"),
            min_notional=Decimal("5"),
        ),
        "DOGEUSDT": SymbolFilters(
            symbol="DOGEUSDT",
            base_asset="DOGE",
            quote_asset="USDT",
            tick_size=Decimal("0.0001"),
            step_size=Decimal("1"),
            min_qty=Decimal("50"),
            min_notional=Decimal("5"),
        ),
        "LINKUSDT": SymbolFilters(
            symbol="LINKUSDT",
            base_asset="LINK",
            quote_asset="USDT",
            tick_size=Decimal("0.001"),
            step_size=Decimal("0.01"),
            min_qty=Decimal("0.1"),
            min_notional=Decimal("5"),
        ),
        "AVAXUSDT": SymbolFilters(
            symbol="AVAXUSDT",
            base_asset="AVAX",
            quote_asset="USDT",
            tick_size=Decimal("0.01"),
            step_size=Decimal("0.001"),
            min_qty=Decimal("0.01"),
            min_notional=Decimal("5"),
        ),
        "LTCUSDT": SymbolFilters(
            symbol="LTCUSDT",
            base_asset="LTC",
            quote_asset="USDT",
            tick_size=Decimal("0.01"),
            step_size=Decimal("0.001"),
            min_qty=Decimal("0.01"),
            min_notional=Decimal("5"),
        ),
        "MATICUSDT": SymbolFilters(
            symbol="MATICUSDT",
            base_asset="MATIC",
            quote_asset="USDT",
            tick_size=Decimal("0.0001"),
            step_size=Decimal("0.1"),
            min_qty=Decimal("10"),
            min_notional=Decimal("5"),
        ),
        "SUIUSDT": SymbolFilters(
            symbol="SUIUSDT",
            base_asset="SUI",
            quote_asset="USDT",
            tick_size=Decimal("0.0001"),
            step_size=Decimal("0.1"),
            min_qty=Decimal("5"),
            min_notional=Decimal("5"),
        ),
        "ARBUSDT": SymbolFilters(
            symbol="ARBUSDT",
            base_asset="ARB",
            quote_asset="USDT",
            tick_size=Decimal("0.0001"),
            step_size=Decimal("0.1"),
            min_qty=Decimal("5"),
            min_notional=Decimal("5"),
        ),
        "OPUSDT": SymbolFilters(
            symbol="OPUSDT",
            base_asset="OP",
            quote_asset="USDT",
            tick_size=Decimal("0.0001"),
            step_size=Decimal("0.1"),
            min_qty=Decimal("5"),
            min_notional=Decimal("5"),
        ),
    }


@lru_cache(maxsize=1)
def get_settings() -> _Settings:
    """Carrega configurações (env override virá em breve)."""
    settings = _Settings()
    if not settings.symbol_filters:
        settings.symbol_filters = _default_symbol_filters()
    return settings

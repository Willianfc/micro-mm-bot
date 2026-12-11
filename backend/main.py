"""FastAPI + WebSocket para telemetria do Micro MM Bot."""
from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any, Dict, List

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .maker_engine import MakerEngine, OrderIntent
from .orderbook_bridge import OrderbookBridge
from .storage import Storage
from .sim_executor import SimExecutor
from .live_executor import LiveExecutor, ExchangeClient, BinanceClient, BybitClient


def _register_orderbook_consumer(callback):
    """Stub para integrar aos feeds existentes.

    Substituir por: correlation_backend.orderbook_bus.subscribe(callback)
    ou qualquer mecanismo já presente no projeto.
    """


app = FastAPI(title="Micro Market Making Bot")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

settings = get_settings()
storage = Storage()
bridge = OrderbookBridge(
    register_consumer=_register_orderbook_consumer,
    redis_channel=get_settings().redis_orderbook_channel,
)
engine = MakerEngine(bridge=bridge, storage=storage)
sim_executor = SimExecutor(engine=engine, bridge=bridge, storage=storage)
live_executor: LiveExecutor | None = None

_ws_clients: set[WebSocket] = set()
_last_intents: List[OrderIntent] = []
_latency_ms: Decimal = Decimal("0")


@app.on_event("startup")
async def _startup() -> None:
    await bridge.start()
    if not settings.simulation_mode:
        clients = _build_live_clients()
        global live_executor
        live_executor = LiveExecutor(engine=engine, clients=clients)
    asyncio.create_task(_engine_loop())


@app.on_event("shutdown")
async def _shutdown() -> None:
    await bridge.close()


async def _engine_loop() -> None:
    global _last_intents
    while True:
        _last_intents = await engine.scan()
        if _last_intents:
            if settings.simulation_mode:
                await sim_executor.process(_last_intents)
                _update_latency(sim_executor.latency_ms)
            elif live_executor:
                await live_executor.process(_last_intents)
                _update_latency(live_executor.latency_ms)
        await _broadcast()
        await asyncio.sleep(settings.scan_interval_ms / 1000)


@app.get("/books")
async def get_books():
    from decimal import Decimal
    result = []
    fees2 = settings.maker_fee_pct * Decimal("2")
    for symbol, snap in bridge._books.items():
        spread_pct = float(snap.spread_pct) * 100
        net_edge = float(snap.spread_pct - fees2 - settings.safety_margin_pct) * 100
        our_bid = float(snap.best_bid - snap.metadata.tick_size)
        our_ask = float(snap.best_ask + snap.metadata.tick_size)
        mid = float(snap.mid_price)
        result.append({
            "symbol": symbol,
            "best_bid": float(snap.best_bid),
            "best_ask": float(snap.best_ask),
            "bid_qty": float(snap.bid_qty),
            "ask_qty": float(snap.ask_qty),
            "mid_price": mid,
            "spread_pct": round(spread_pct, 6),
            "net_edge_pct": round(net_edge, 6),
            "our_bid": our_bid,
            "our_ask": our_ask,
            "active": net_edge > 0,
        })
    result.sort(key=lambda x: x["net_edge_pct"], reverse=True)
    return result

@app.get("/fills/by-symbol")
async def fills_by_symbol():
    rows = storage.sqlite_conn.execute(
        "SELECT symbol, COUNT(*) as fills, SUM(CAST(pnl AS REAL)) as pnl FROM fills GROUP BY symbol ORDER BY pnl DESC"
    ).fetchall()
    return [{"symbol": r[0], "fills": r[1], "pnl": round(r[2], 4)} for r in rows]


@app.get("/strategy/summary")
async def strategy_summary():
    return storage.strategy_summary()


@app.get("/fills/mode")
async def fills_by_mode():
    rows = storage.sqlite_conn.execute(
        "SELECT mode, COUNT(*) as fills, SUM(CAST(pnl AS REAL)) as pnl FROM fills GROUP BY mode"
    ).fetchall()
    return [{"mode": r[0], "fills": r[1], "pnl": round(r[2], 6)} for r in rows]

@app.websocket(settings.ws_path)
async def ws_stream(ws: WebSocket) -> None:
    await ws.accept()
    _ws_clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        _ws_clients.discard(ws)


async def _broadcast() -> None:
    if not _ws_clients:
        return
    payload = _telemetry_payload()
    living = set()
    for ws in list(_ws_clients):
        try:
            await ws.send_json(payload)
            living.add(ws)
        except WebSocketDisconnect:
            continue
    _ws_clients.clear()
    _ws_clients.update(living)


def _telemetry_payload() -> Dict[str, Any]:
    inventory = []
    for symbol in settings.symbol_filters.keys():
        inventory.append(
            {
                "symbol": symbol,
                "qty": str(storage.get_inventory_qty(symbol)),
                "value_usd": str(storage.get_inventory_value(symbol)),
            }
        )

    recent_fills = storage.get_recent_fills()
    return {
        "mode": settings.mode,
        "halted": engine.halted,
        "pnl": str(storage.get_total_pnl()),
        "latency_ms": str(_latency_ms),
        "open_orders": len(engine.active_orders),
        "pending_intents": [
            {
                "symbol": intent.symbol,
                "side": intent.side,
                "price": str(intent.price),
                "quantity": str(intent.quantity),
                "mode": intent.mode,
                "reason": intent.reason,
            }
            for intent in _last_intents
        ],
        "inventory": inventory,
        "recent_fills": recent_fills,
        "safety_trips": storage.get_safety_trips(),
    }


def _update_latency(value: Decimal) -> None:
    global _latency_ms
    _latency_ms = value


def _build_live_clients() -> Dict[str, ExchangeClient]:
    clients: Dict[str, ExchangeClient] = {}
    if settings.binance_api_key and settings.binance_api_secret:
        clients["binance_spot"] = BinanceClient(
            api_key=settings.binance_api_key,
            api_secret=settings.binance_api_secret,
            base_url=settings.binance_rest_url,
        )
    if settings.bybit_api_key and settings.bybit_api_secret:
        clients["bybit_spot"] = BybitClient(
            api_key=settings.bybit_api_key,
            api_secret=settings.bybit_api_secret,
            base_url=settings.bybit_rest_url,
            category=settings.bybit_category,
        )
    return clients

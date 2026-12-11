# Micro Market Making Bot

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-williandev-blue)](https://ko-fi.com/williandev)

Micro-efficient market-making engine focused on capturing minimal spreads
(~US$0.01 net) with passive orders. Two operating modes: **Spread Capture**
(USDT profit with dynamic break-even over fees + slippage + margin) and
**Dust Accumulation** (finishes each cycle holding more of the base asset).
Ships with its own FastAPI telemetry layer and React dashboard.

## Features

- **Passive maker orders** — quotes inside the spread, refresh loop every
  `SCAN_INTERVAL_MS` with configurable execution timeout
- **Two modes** — `spread` (net USDT profit) / `dust` (accumulate base
  asset); dynamic break-even covers maker/taker fees, slippage and margin
- **Simulated + live executors** — `sim_executor` (default, safe) and
  `live_executor` behind `SIMULATION_MODE`
- **Inventory guard** — `MAX_INVENTORY_VALUE` caps exposure
- **Telemetry API + WS** — FastAPI streams fills, inventory and PnL to a
  Vite/React dashboard
- **Tested core** — `tests/test_maker_engine.py` covers the engine

## Stack

Python 3.10+ (FastAPI, pydantic-settings, Redis optional, httpx) · React 18
+ Vite (JSX) · SQLite storage.

## Quickstart

```powershell
cd micro_mm_bot
python -m venv .venv; .venv\Scripts\activate
pip install -r backend\requirements.txt
uvicorn backend.main:app --port 6080        # backend + WS telemetry

cd frontend; npm install; npm run dev       # dashboard :5173
```

## Configuration

Copy `.env.example` to `.env` (never commit `.env`):

| Variable | What it is |
|---|---|
| `SIMULATION_MODE` | `true` (default) simulates fills; `false` needs exchange keys |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | Binance → API Management (trade scope only — **never enable withdrawals**) |
| `MODE` | `spread` = USDT profit · `dust` = accumulate base asset |
| `BASE_ORDER_SIZE_USD`, `MAX_INVENTORY_VALUE` | size & exposure caps |
| `MAKER_FEE_PCT`, `TAKER_FEE_PCT`, `MIN_NET_EDGE_PCT` | economics |
| `SCAN_INTERVAL_MS`, `EXECUTION_TIMEOUT_MS` | loop cadence |
| `VITE_WS_URL` | dashboard → backend WebSocket (`frontend/.env`) |

## Project structure

```
micro_mm_bot/
├── backend/
│   ├── config.py            # pydantic-settings engine config
│   ├── maker_engine.py      # main loop (spread/dust)
│   ├── orderbook_bridge.py  # orderbook integration
│   ├── storage.py           # inventory / fills persistence
│   ├── live_executor.py     # real exchange client
│   ├── sim_executor.py      # simulated fills
│   └── main.py              # FastAPI + WS telemetry
├── frontend/                # Vite + React dashboard
└── tests/                   # engine tests
```

## Known limitations

- Micro-spread edge depends on your fee tier — tune `MAKER_FEE_PCT` to your
  account VIP level
- `live_executor` is a thin adapter — review before wiring real keys
- SQLite single-file storage; fine for one instance

## ⚠️ Risk disclaimer

Market making carries real risk of loss (inventory, adverse selection).
Provided as-is for educational purposes. Start with `SIMULATION_MODE=true`.

---

## ☕ Support this project

This project is open-source and free. If it helped you, consider supporting —
it keeps development going and new bots coming.

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/williandev)

**Crypto donations**

| Coin | Address |
|-------|----------|
| Solana (SOL) | `G72iZdL88jHPgU3N2nPACVea9vrXJnMPBEwFp7MKg1S3` |
| Ethereum (ETH) | `0x9B61b863a3B88feCb98F7530e6Caf7D620a35E6f` |
| Bitcoin (BTC) | `bc1qc7ds7jtypuc9tu09x8txvx5pfxaap8qtae7at7` |

**Contact:** willianfcamara.dev@gmail.com

---

---

# Bot de Market Making Micro

Engine de market making micro-eficiente focada em capturar spreads mínimos
(~US$0,01 líquido) com ordens passivas. Dois modos: **Spread Capture**
(lucro em USDT com break-even dinâmico sobre fees + slippage + margem) e
**Dust Accumulation** (termina cada ciclo com mais unidades do ativo base).
Vem com telemetria FastAPI própria e dashboard React.

## Features

- **Ordens maker passivas** — cota dentro do spread, loop de refresh a cada
  `SCAN_INTERVAL_MS` com timeout de execução configurável
- **Dois modos** — `spread` (lucro em USDT) / `dust` (acumula ativo base);
  break-even dinâmico cobre fees maker/taker, slippage e margem
- **Executors simulado + real** — `sim_executor` (padrão, seguro) e
  `live_executor` atrás do `SIMULATION_MODE`
- **Guarda de inventário** — `MAX_INVENTORY_VALUE` limita exposição
- **API + WS de telemetria** — FastAPI envia fills, inventário e PnL ao
  dashboard Vite/React
- **Core testado** — `tests/test_maker_engine.py`

## Stack

Python 3.10+ (FastAPI, pydantic-settings, Redis opcional, httpx) · React 18
+ Vite (JSX) · SQLite.

## Como rodar

```powershell
cd micro_mm_bot
python -m venv .venv; .venv\Scripts\activate
pip install -r backend\requirements.txt
uvicorn backend.main:app --port 6080        # backend + telemetria WS

cd frontend; npm install; npm run dev       # dashboard :5173
```

## Configuração

Copie `.env.example` para `.env` (nunca commite `.env`):

| Variável | O que é |
|---|---|
| `SIMULATION_MODE` | `true` (padrão) simula fills; `false` exige chaves da exchange |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | Binance → API Management (só scope trade — **nunca habilite saque**) |
| `MODE` | `spread` = lucro USDT · `dust` = acumula ativo base |
| `BASE_ORDER_SIZE_USD`, `MAX_INVENTORY_VALUE` | tamanho e teto de exposição |
| `MAKER_FEE_PCT`, `TAKER_FEE_PCT`, `MIN_NET_EDGE_PCT` | economia |
| `SCAN_INTERVAL_MS`, `EXECUTION_TIMEOUT_MS` | cadência do loop |
| `VITE_WS_URL` | WebSocket do backend (`frontend/.env`) |

## Limitações conhecidas

- Edge de micro-spread depende do seu nível de fee — ajuste
  `MAKER_FEE_PCT` ao seu VIP
- `live_executor` é adaptador fino — revise antes de plugar chaves reais
- SQLite single-file; ok para uma instância

## ⚠️ Aviso de risco

Market making tem risco real (inventário, seleção adversa). As-is, uso
educacional. Comece com `SIMULATION_MODE=true`.

## ☕ Apoie o projeto

Este projeto é open-source e gratuito. Se ele te ajudou, considere apoiar —
ajuda a manter o desenvolvimento e novos bots chegando.

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/williandev)

**Doações em cripto**

| Moeda | Endereço |
|-------|----------|
| Solana (SOL) | `G72iZdL88jHPgU3N2nPACVea9vrXJnMPBEwFp7MKg1S3` |
| Ethereum (ETH) | `0x9B61b863a3B88feCb98F7530e6Caf7D620a35E6f` |
| Bitcoin (BTC) | `bc1qc7ds7jtypuc9tu09x8txvx5pfxaap8qtae7at7` |

**Contato:** willianfcamara.dev@gmail.com

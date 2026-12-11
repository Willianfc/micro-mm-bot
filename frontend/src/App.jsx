import { useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Clock,
  DollarSign,
  Package,
  Radio,
  RefreshCw,
  TrendingUp,
} from 'lucide-react'
import './App.css'

const API_BASE = `http://${window.location.hostname}:6080`

function useBooks() {
  const [books, setBooks] = useState([])
  const [fills, setFills] = useState([])
  useEffect(() => {
    const fetchAll = async () => {
      try {
        const [b, f] = await Promise.all([
          fetch(`${API_BASE}/books`).then(r => r.json()),
          fetch(`${API_BASE}/fills/by-symbol`).then(r => r.json()),
        ])
        setBooks(b)
        setFills(f)
      } catch {}
    }
    fetchAll()
    const t = setInterval(fetchAll, 1500)
    return () => clearInterval(t)
  }, [])
  return { books, fills }
}

function useStrategySummary() {
  const [summary, setSummary] = useState({ mode: 'unknown', fills: '0', pnl: '0', inventory_value: '0' })
  useEffect(() => {
    let active = true
    const fetchSummary = async () => {
      try {
        const res = await fetch(`${API_BASE}/strategy/summary`)
        if (!res.ok) return
        const payload = await res.json()
        if (active) setSummary(payload)
      } catch (err) {}
    }
    fetchSummary()
    const interval = setInterval(fetchSummary, 3000)
    return () => {
      active = false
      clearInterval(interval)
    }
  }, [])
  return summary
}

const WS_URL = import.meta.env.VITE_WS_URL ?? 'ws://localhost:6080/ws/stream'

const initialPayload = {
  mode: 'spread',
  halted: false,
  pnl: '0',
  latency_ms: '0',
  open_orders: 0,
  pending_intents: [],
  inventory: [],
  recent_fills: [],
  safety_trips: 0,
}

const fmtUsd = (value) =>
  Number(value ?? 0).toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
  })

const fmtNumber = (value, digits = 2) =>
  Number(value ?? 0).toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })

function useTelemetry() {
  const [payload, setPayload] = useState(initialPayload)
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let ws
    let closed = false

    const connect = () => {
      ws = new WebSocket(WS_URL)
      ws.onopen = () => setConnected(true)
      ws.onclose = () => {
        setConnected(false)
        if (!closed) setTimeout(connect, 1500)
      }
      ws.onerror = () => ws?.close()
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)
          setPayload((prev) => ({ ...prev, ...data }))
        } catch (err) {
          console.error('Invalid payload', err)
        }
      }
    }

    connect()

    return () => {
      closed = true
      ws?.close()
    }
  }, [])

  return { payload, connected }
}

const StatusBadge = ({ connected }) => (
  <div className={`badge ${connected ? 'badge-green' : 'badge-yellow'}`}>
    <Radio size={14} />
    {connected ? 'LIVE FEED' : 'RECONNECTING'}
  </div>
)

const StatCard = ({ icon: Icon, label, value, sub, colorClass }) => (
  <div className="stat-card">
    <div className="stat-header">
      <div className={`stat-icon-wrap ${colorClass}`}>
        <Icon size={18} />
      </div>
      <span className="stat-label">{label}</span>
    </div>
    <div className="stat-value">{value}</div>
    {sub && <div className="stat-sub">{sub}</div>}
  </div>
)

const Panel = ({ title, subtitle, icon: Icon, children }) => (
  <div className="rounded-xl border border-white/5 bg-surface-800/60 p-5 backdrop-blur-sm">
    <div className="flex items-center gap-2 mb-4">
      {Icon && <Icon className="w-4 h-4 text-accent-cyan" />}
      <div>
        <div className="text-[10px] font-semibold text-slate-500 uppercase tracking-widest">{subtitle}</div>
        <h2 className="text-sm font-semibold text-white">{title}</h2>
      </div>
    </div>
    {children}
  </div>
)

function LiveBookCard({ book, fillData }) {
  const pnl = fillData?.pnl ?? 0
  const fills = fillData?.fills ?? 0
  const edge = book.net_edge_pct
  const edgeColor = edge > 0 ? '#22c55e' : edge > -0.02 ? '#f59e0b' : '#ef4444'

  // Spread bar: bid side | mid | ask side
  // our_bid is 1 tick below best_bid, our_ask 1 tick above best_ask
  const totalRange = book.best_ask - book.best_bid
  const fmtP = (p) => p < 0.01 ? p.toFixed(6) : p < 1 ? p.toFixed(4) : p < 100 ? p.toFixed(2) : p.toFixed(1)

  return (
    <div style={{
      background: book.active ? 'rgba(34,197,94,0.04)' : 'rgba(255,255,255,0.02)',
      border: `1px solid ${book.active ? 'rgba(34,197,94,0.2)' : 'rgba(255,255,255,0.05)'}`,
      borderRadius: 10, padding: '12px 14px', minWidth: 200,
    }}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
        <span style={{ fontWeight: 700, fontSize: '0.82rem', color: '#e2e8f0' }}>{book.symbol}</span>
        <span style={{
          fontSize: '0.68rem', fontWeight: 700, padding: '2px 7px', borderRadius: 4,
          background: book.active ? 'rgba(34,197,94,0.15)' : 'rgba(100,116,139,0.2)',
          color: book.active ? '#22c55e' : '#64748b',
        }}>{book.active ? 'ATIVO' : 'AGUARDANDO'}</span>
      </div>

      {/* Mid price */}
      <div style={{ fontSize: '1.1rem', fontWeight: 700, color: '#fff', fontFamily: 'monospace', marginBottom: 6 }}>
        ${fmtP(book.mid_price)}
      </div>

      {/* Visual book bar */}
      <div style={{ marginBottom: 8 }}>
        {/* Labels */}
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.65rem', color: '#64748b', marginBottom: 3 }}>
          <span>NOSSA BID</span>
          <span>SPREAD</span>
          <span>NOSSA ASK</span>
        </div>
        {/* Bar */}
        <div style={{ display: 'flex', height: 20, borderRadius: 4, overflow: 'hidden', gap: 1 }}>
          {/* Bid side depth */}
          <div style={{ flex: 3, background: 'rgba(34,197,94,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'flex-end', paddingRight: 4 }}>
            <span style={{ fontSize: '0.62rem', color: '#22c55e', fontFamily: 'monospace' }}>{fmtP(book.our_bid)}</span>
          </div>
          {/* Our bid marker */}
          <div style={{ width: 3, background: '#22c55e' }} title="Nossa ordem BID" />
          {/* Spread gap */}
          <div style={{ flex: 1, background: 'rgba(255,255,255,0.04)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <span style={{ fontSize: '0.58rem', color: '#94a3b8' }}>{(book.spread_pct).toFixed(4)}%</span>
          </div>
          {/* Our ask marker */}
          <div style={{ width: 3, background: '#ef4444' }} title="Nossa ordem ASK" />
          {/* Ask side depth */}
          <div style={{ flex: 3, background: 'rgba(239,68,68,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'flex-start', paddingLeft: 4 }}>
            <span style={{ fontSize: '0.62rem', color: '#ef4444', fontFamily: 'monospace' }}>{fmtP(book.our_ask)}</span>
          </div>
        </div>
        {/* Depth */}
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.63rem', color: '#475569', marginTop: 2 }}>
          <span>vol: {book.bid_qty?.toFixed(2)}</span>
          <span>vol: {book.ask_qty?.toFixed(2)}</span>
        </div>
      </div>

      {/* Net edge */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.72rem' }}>
        <div>
          <span style={{ color: '#64748b' }}>Net Edge: </span>
          <span style={{ color: edgeColor, fontWeight: 700, fontFamily: 'monospace' }}>
            {edge > 0 ? '+' : ''}{edge.toFixed(4)}%
          </span>
        </div>
        {fills > 0 && (
          <div style={{ textAlign: 'right' }}>
            <span style={{ color: '#64748b' }}>{fills}x fills </span>
            <span style={{ color: pnl >= 0 ? '#22c55e' : '#ef4444', fontWeight: 700 }}>
              {pnl >= 0 ? '+' : ''}${pnl.toFixed(4)}
            </span>
          </div>
        )}
      </div>
    </div>
  )
}

function StrategySummary({ summary }) {
  return (
    <div className="strategy-summary">
      <div>
        <span className="summary-label">Modo</span>
        <h3 className="summary-value">{summary.mode?.toUpperCase() ?? '—'}</h3>
      </div>
      <div>
        <span className="summary-label">Fills</span>
        <strong>{summary.fills}</strong>
      </div>
      <div>
        <span className="summary-label">Inventário</span>
        <strong>{fmtUsd(summary.inventory_value)}</strong>
      </div>
      <div>
        <span className="summary-label">PnL</span>
        <strong>{fmtUsd(summary.pnl)}</strong>
      </div>
    </div>
  )
}

function App() {
  const { payload, connected } = useTelemetry()
  const summary = useStrategySummary()
  const { books, fills: symbolFills } = useBooks()
  const fillsBySymbol = useMemo(() => {
    const map = {}
    symbolFills.forEach(f => { map[f.symbol] = f })
    return map
  }, [symbolFills])
  const inventory = useMemo(
    () => [...(payload.inventory ?? [])].sort((a, b) => Number(b.value_usd) - Number(a.value_usd)),
    [payload.inventory],
  )
  const fills = payload.recent_fills ?? []
  const intents = payload.pending_intents ?? []

  return (
    <div className="page">
      <div className="header">
        <div>
          <h1 className="header-title">{payload.mode.toUpperCase()} MODE</h1>
          <p className="header-sub">Micro Market Making Control</p>
        </div>
        <div className="status-badges">
          <StatusBadge connected={connected} />
          <span className="badge badge-ghost">{WS_URL.replace('ws://', '')}</span>
        </div>
      </div>

      {/* Stats Grid */}
      <div className="stats-grid">
        <StatCard
          icon={DollarSign}
          label="P&L Acumulado"
          value={fmtUsd(summary.pnl ?? payload.pnl)}
          sub="Realizado + não realizado"
          colorClass="green"
        />
        <StatCard
          icon={Clock}
          label="Latência Média"
          value={`${fmtNumber(payload.latency_ms, 1)} ms`}
          sub="Round-trip executor"
          colorClass="yellow"
        />
        <StatCard
          icon={Package}
          label="Ordens Abertas"
          value={payload.open_orders ?? 0}
          sub="Pendentes de execução"
          colorClass="cyan"
        />
        <StatCard
          icon={AlertTriangle}
          label="Safety Trips"
          value={payload.safety_trips ?? 0}
          sub="Interrupções por limite"
          colorClass="red"
        />
      </div>

      <StrategySummary summary={summary} />

      {/* Live Books */}
      {books.length > 0 && (
        <div className="panel">
          <div className="panel-header">
            <BookOpen size={16} />
            <div>
              <div className="panel-sub">Mercado em Tempo Real</div>
              <div className="panel-title">Live Book — Posições e Oportunidades</div>
            </div>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 10 }}>
            {books.map(book => (
              <LiveBookCard key={book.symbol} book={book} fillData={fillsBySymbol[book.symbol]} />
            ))}
          </div>
        </div>
      )}

      {/* Inventory */}
      <div className="panel">
        <div className="panel-header">
          <Package size={16} />
          <div>
            <div className="panel-sub">Inventário</div>
            <div className="panel-title">Saldo por Símbolo</div>
          </div>
        </div>
        {inventory.length === 0 ? (
          <div className="empty-state">Sem inventário registrado.</div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Par</th>
                  <th className="right">Qtd</th>
                  <th className="right">Valor (USDT)</th>
                  <th>Distribuição</th>
                </tr>
              </thead>
              <tbody>
                {inventory.map((item) => {
                  const value = Number(item.value_usd || 0)
                  const maxValue = Math.max(...inventory.map((i) => Number(i.value_usd || 0)))
                  const percentage = maxValue > 0 ? (value / maxValue) * 100 : 0
                  return (
                    <tr key={item.symbol}>
                      <td><strong>{item.symbol}</strong></td>
                      <td className="right" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{fmtNumber(item.qty)}</td>
                      <td className="right" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{fmtUsd(item.value_usd)}</td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                          <div className="progress-track">
                            <div className="progress-fill" style={{ width: `${percentage}%` }} />
                          </div>
                          <span style={{ fontSize: '0.75rem', color: '#64748b', width: '32px', textAlign: 'right' }}>{percentage.toFixed(0)}%</span>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Two Column Layout */}
      <div className="two-col">
        {/* Pending Intents */}
        <div className="panel">
          <div className="panel-header">
            <RefreshCw size={16} />
            <div>
              <div className="panel-sub">Execução</div>
              <div className="panel-title">Intenções Pendentes</div>
            </div>
          </div>
          {intents.length === 0 ? (
            <div className="empty-state">Nenhuma ordem aguardando posição no book.</div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Par</th>
                    <th>Side</th>
                    <th className="right">Preço</th>
                    <th className="right">Qtd</th>
                    <th>Motivo</th>
                  </tr>
                </thead>
                <tbody>
                  {intents.map((intent, idx) => (
                    <tr key={`${intent.symbol}-${idx}`}>
                      <td><strong>{intent.symbol}</strong></td>
                      <td>
                        <span className={intent.side === 'buy' ? 'badge-buy' : 'badge-sell'}>
                          {intent.side.toUpperCase()}
                        </span>
                      </td>
                      <td className="right" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{fmtNumber(intent.price)}</td>
                      <td className="right" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{fmtNumber(intent.quantity)}</td>
                      <td style={{ fontSize: '0.75rem', color: '#64748b' }}>{intent.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Recent Fills */}
        <div className="panel">
          <div className="panel-header">
            <Activity size={16} />
            <div>
              <div className="panel-sub">Fills Recentes</div>
              <div className="panel-title">Últimas Execuções</div>
            </div>
          </div>
          {fills.length === 0 ? (
            <div className="empty-state">Ainda sem fills simulados ou reais.</div>
          ) : (
            <div>
              {fills.map((fill) => {
                const pnlNumber = Number(fill.pnl || 0)
                return (
                  <div key={fill.order_id} className="fill-row">
                    <div className="fill-left">
                      <div className={`fill-bar ${pnlNumber >= 0 ? 'green' : 'red'}`} />
                      <div>
                        <div className="fill-symbol">{fill.symbol}</div>
                        <div className="fill-detail">{fmtNumber(fill.quantity)} @ {fmtNumber(fill.price)}</div>
                      </div>
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      <div className={`fill-pnl ${pnlNumber >= 0 ? 'green' : 'red'}`}>
                        {pnlNumber >= 0 ? '+' : ''}{fmtUsd(fill.pnl)}
                      </div>
                      <div className="fill-pnl-label">P&L</div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>

      <div className="footer">
        Micro MM Bot v1.0 — {connected ? 'Conectado' : 'Desconectado'} — {WS_URL}
      </div>
    </div>
  )
}

export default App

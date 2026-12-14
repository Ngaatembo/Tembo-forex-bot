import { useCallback, useEffect, useState } from 'react';
import { Bot, RefreshCw } from 'lucide-react';
import { apiGet, apiPost } from '../lib/api';
import type { ApiError } from '../lib/api';
import { humanize, money, price } from '../lib/format';
import { Card, Empty, ErrorBlock, KV, PageHeader, Pill, Segmented } from '../components/ui';
import DemoTradeCard from '../components/DemoTradeCard';
import SignalTradeCard from '../components/SignalTradeCard';
import OpenPositionsCard from '../components/OpenPositionsCard';
import AutoTradeCard from '../components/AutoTradeCard';
import WeeklyReviewCard from '../components/WeeklyReviewCard';
import type { Tone } from '../lib/format';

interface Donchian {
  state: string;
  signal: string | null;
  prior_channel_high?: number;
  prior_channel_low?: number;
  ema200?: number;
  last_close?: number;
}

interface SessionState {
  state: string;
  signal?: string | null;
  range_high?: number;
  range_low?: number;
}

interface Briefing {
  instrument: string;
  data_source: string;
  current_price: number | null;
  last_completed_close: number | null;
  market_analysis: {
    regime: string | null;
    rsi_14: number | null;
    atr_14: number | null;
    sma10_above_sma50: boolean;
    macro_risk: string;
    macro_reason: string;
  };
  strategies: { donchian: Donchian; session: SessionState };
  decision: string;
  decision_reason: string;
  signal: string | null;
  strategy: string | null;
  risk_plan: {
    equity: number;
    equity_source: string;
    risk_pct: number;
    risk_amount: number;
    atr: number;
    stop_distance: number;
    size_units_approx: number | null;
    suggested_entry?: number;
    suggested_stop?: number;
    suggested_target_2r?: number;
    aggregate_heat?: { total_pct: number; cap_pct: number; exceeded: boolean };
    live_spread?: { spread: number | null } | null;
  } | null;
  mt5_guard?: { ticket: number; symbol: string; type: string; issues: string[] }[];
  mt5: { connected: boolean; open_positions_this_symbol: unknown[] };
  companion: { direction: string; support: { action: string; headline: string; r_multiple: number | null } } | null;
}

function decisionTone(d: string): Tone {
  return d === 'SIGNAL_READY' ? 'good' : 'warn';
}

interface ForwardStatus {
  aggregate: {
    signals_total: number;
    closed_trades: number;
    open_trades: number;
    win_rate_pct: number | null;
    profit_factor_r: number | null;
    sum_r: number;
    compounded_pct_at_phase_a_risk: number;
    max_drawdown_pct_compounded: number;
    regimes_seen: string[];
    span_days: number | null;
  };
  recent_signals: { direction: string; status: string; r_multiple: number | null; exit_reason: string | null }[];
}

export default function BotBriefing({ go }: { go: (r: string) => void }) {
  const [instrument, setInstrument] = useState<string>('USD/JPY');
  const [riskPct, setRiskPct] = useState('1');
  // One PIN for every trade button on this page, remembered for the session
  // (sessionStorage) so a reload or card switch never strands a press with
  // an empty PIN box again.
  const [tradePin, setTradePin] = useState(() => sessionStorage.getItem('tembo_trade_pin') ?? '');
  useEffect(() => {
    if (tradePin) sessionStorage.setItem('tembo_trade_pin', tradePin);
  }, [tradePin]);
  const [data, setData] = useState<Briefing | null>(null);
  const [forward, setForward] = useState<ForwardStatus | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const load = useCallback(async () => {
    try {
      const b = await apiGet<Briefing>(
        `/bot/briefing?instrument=${encodeURIComponent(instrument)}&timeframe=h1&risk_pct=${encodeURIComponent(riskPct || '1')}`,
        { fresh: true },
      );
      setData(b);
      setError(null);
      try {
        setForward(await apiGet<ForwardStatus>('/bot/forward/status', { fresh: true }));
      } catch {
        /* forward card stays hidden until tracker has data */
      }
    } catch (e) {
      setError(e as ApiError);
    }
  }, [instrument, riskPct]);

  useEffect(() => {
    void load();
    const t = setInterval(() => void load(), 30000);
    return () => clearInterval(t);
  }, [load]);

  const d = data?.strategies.donchian;
  const s = data?.strategies.session;

  return (
    <div>
      <PageHeader
        title="Bot briefing"
        action={
          <button
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        }
      >
        Everything Tembo knows, in one controlled view: live market analysis, strategy states,
        the gated decision, and risk sizing from your real MT5 equity. Tembo only sends an order
        to your <span className="font-medium text-fg">demo</span> account when you press Confirm;
        real money stays switched off.
      </PageHeader>

      <Segmented
        options={['USD/JPY', 'EUR/USD', 'GBP/USD', 'XAU/USD']}
        value={instrument}
        onChange={(v) => setInstrument(v)}
      />

      {error && !data ? (
        <div className="mt-4"><ErrorBlock error={error} onRetry={() => void load()} /></div>
      ) : !data ? (
        <div className="mt-4 text-sm text-muted">Loading live briefing…</div>
      ) : (
        <div className="mt-4 space-y-4">
          <section className="rounded-2xl border border-line bg-panel p-4 sm:p-5">
            <div className="flex flex-wrap items-center gap-2">
              <Bot className="h-5 w-5 text-gold" />
              <span className="num text-2xl font-semibold">{price(data.current_price, instrument)}</span>
              <span className="text-xs text-muted">{instrument} · live via {humanize(data.data_source)}</span>
              <Pill tone={decisionTone(data.decision)}>{humanize(data.decision)}</Pill>
              {data.signal && <Pill tone={data.signal === 'BUY' ? 'good' : 'bad'}>{data.signal}{data.strategy ? ` · ${humanize(data.strategy)}` : ''}</Pill>}
            </div>
            <p className="mt-2 text-sm leading-relaxed text-muted">{data.decision_reason}</p>
            {data.mt5.open_positions_this_symbol.length > 0 && (
              <p className="mt-1 text-xs text-fg">
                MT5: {data.mt5.open_positions_this_symbol.length} open position(s) on this symbol — mirrored live in the MT5 tab.
              </p>
            )}
          </section>

          <SignalTradeCard instrument={instrument} pin={tradePin} onPinChange={setTradePin} />

          <AutoTradeCard pin={tradePin} onPinChange={setTradePin} />

          <WeeklyReviewCard />

          <OpenPositionsCard pin={tradePin} onPinChange={setTradePin} />

          <DemoTradeCard pin={tradePin} onPinChange={setTradePin} />

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Card title="Market analysis (H1)" subtitle="Completed candles only">
              <KV k="Regime" v={humanize(data.market_analysis.regime)} />
              <KV k="RSI(14)" v={<span className="num">{data.market_analysis.rsi_14 ?? '—'}</span>} />
              <KV k="ATR(14)" v={<span className="num">{data.market_analysis.atr_14 ?? '—'}</span>} />
              <KV k="SMA10 > SMA50" v={data.market_analysis.sma10_above_sma50 ? 'Yes — uptrend lean' : 'No — downtrend lean'} />
              <KV k="News risk" v={<Pill tone={data.market_analysis.macro_risk === 'HIGH' ? 'bad' : 'good'}>{humanize(data.market_analysis.macro_risk)}</Pill>} />
              <p className="mt-2 text-xs leading-relaxed text-muted">{data.market_analysis.macro_reason}</p>
            </Card>

            <Card title="Strategy states" subtitle="Donchian breakout · Asian-session range">
              <KV k="Donchian 24/12" v={<Pill tone={d?.signal ? 'good' : 'muted'}>{humanize(d?.state ?? '—')}</Pill>} />
              {d?.prior_channel_high != null && <KV k="Channel high" v={<span className="num">{price(d.prior_channel_high, instrument)}</span>} />}
              {d?.prior_channel_low != null && <KV k="Channel low" v={<span className="num">{price(d.prior_channel_low, instrument)}</span>} />}
              {d?.ema200 != null && <KV k="EMA200 filter" v={<span className="num">{price(d.ema200, instrument)}</span>} />}
              <div className="my-2 border-t border-line" />
              <KV k="Session range" v={<Pill tone={s?.signal ? 'good' : 'muted'}>{humanize(s?.state ?? '—')}</Pill>} />
              {s?.range_high != null && <KV k="Range high" v={<span className="num">{price(s.range_high, instrument)}</span>} />}
              {s?.range_low != null && <KV k="Range low" v={<span className="num">{price(s.range_low, instrument)}</span>} />}
            </Card>

            <Card title="Risk plan (real equity)" subtitle={data.risk_plan ? `Sized from ${data.risk_plan.equity_source}` : 'Connect MT5 for live equity'}>
              <div className="mb-2">
                <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Risk % per trade</label>
                <input
                  className="w-full rounded-lg border border-line bg-panel-2 px-3 py-2 text-sm text-fg outline-none focus:border-gold/60"
                  inputMode="decimal"
                  value={riskPct}
                  onChange={(e) => setRiskPct(e.target.value)}
                />
              </div>
              {data.risk_plan ? (
                <>
                  <KV k="Equity" v={<span className="num">{money(data.risk_plan.equity)}</span>} />
                  <KV k="Risk amount" v={<span className="num">{money(data.risk_plan.risk_amount)}</span>} />
                  <KV k="Stop distance" v={<span className="num">{price(data.risk_plan.stop_distance, instrument)}</span>} />
                  <KV k="Size (approx units)" v={<span className="num font-semibold">{data.risk_plan.size_units_approx ?? '—'}</span>} />
                  {data.risk_plan.aggregate_heat && (
                    <KV k="Aggregate heat" v={<span className="num">{data.risk_plan.aggregate_heat.total_pct}% / {data.risk_plan.aggregate_heat.cap_pct}% cap</span>} />
                  )}
                  {data.risk_plan.live_spread?.spread != null && (
                    <KV k="Live MT5 spread" v={<span className="num">{data.risk_plan.live_spread.spread}</span>} />
                  )}
                  {data.risk_plan.suggested_entry != null && (
                    <>
                      <KV k="Suggested entry" v={<span className="num">{price(data.risk_plan.suggested_entry, instrument)}</span>} />
                      <KV k="Suggested stop" v={<span className="num text-down">{price(data.risk_plan.suggested_stop, instrument)}</span>} />
                      <KV k="Suggested target (2R)" v={<span className="num text-up">{price(data.risk_plan.suggested_target_2r, instrument)}</span>} />
                    </>
                  )}
                  <p className="mt-2 text-[11px] leading-relaxed text-muted">
                    Placing it yourself? Use exactly this entry, stop and target in MT5. Or press the demo-confirm
                    button above and Tembo sends it with the stop/target attached — demo account only.
                  </p>
                  {data.decision === 'SIGNAL_READY' && data.signal && data.risk_plan.suggested_stop != null && (
                    <button
                      onClick={async () => {
                        try {
                          await apiPost('/companion/plans', {
                            instrument,
                            timeframe: 'h1',
                            direction: data.signal,
                            entry_price: data.risk_plan!.suggested_entry,
                            stop_loss: data.risk_plan!.suggested_stop,
                            take_profit: data.risk_plan!.suggested_target_2r,
                            risk_pct: Number(riskPct),
                            thesis: `Bot briefing ${data.strategy ?? ''} signal`,
                          });
                          go('companion');
                        } catch (e) {
                          window.alert(`Could not declare plan: ${(e as Error).message}`);
                        }
                      }}
                      className="mt-3 w-full rounded-lg bg-gold px-3 py-2.5 text-sm font-semibold text-ink"
                    >
                      I approve — declare companion plan & guide me
                    </button>
                  )}
                </>
              ) : (
                <Empty title="No risk plan yet">Connect MT5 (MT5 live tab) so Tembo can size from your real equity.</Empty>
              )}
            </Card>
          </div>

          {data.mt5_guard && data.mt5_guard.length > 0 && (
            <div className="rounded-2xl border border-down/40 bg-down-soft p-4">
              <div className="text-sm font-semibold text-fg">⚠ MT5 guard — small things that cost money</div>
              <ul className="mt-1.5 space-y-1">
                {data.mt5_guard.map((g) => (
                  <li key={g.ticket} className="num text-xs text-muted">
                    #{g.ticket} {g.symbol} {g.type}: <span className="font-semibold text-down">{g.issues.map((i) => humanize(i)).join(' · ')}</span>
                    {' '}— add a stop in MT5 or declare a companion plan.
                  </li>
                ))}
              </ul>
            </div>
          )}

          {forward && (
            <Card title="Phase A forward test — Donchian XAU/H1" subtitle="Frozen protocol, real candles, outcomes recorded before results — interim at ≥100 trades/≥3 months, graduation ≥200/≥6mo">
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <div><div className="text-[11px] font-medium uppercase tracking-wider text-faint">Signals</div><div className="num mt-1 text-xl font-semibold">{forward.aggregate.signals_total}</div></div>
                <div><div className="text-[11px] font-medium uppercase tracking-wider text-faint">Closed · PF(R)</div><div className="num mt-1 text-xl font-semibold">{forward.aggregate.closed_trades} · {forward.aggregate.profit_factor_r ?? '—'}</div></div>
                <div><div className="text-[11px] font-medium uppercase tracking-wider text-faint">Sum R · 0.5% risk</div><div className={`num mt-1 text-xl font-semibold ${forward.aggregate.sum_r < 0 ? 'text-down' : 'text-up'}`}>{forward.aggregate.sum_r}R · {forward.aggregate.compounded_pct_at_phase_a_risk}%</div></div>
                <div><div className="text-[11px] font-medium uppercase tracking-wider text-faint">Max DD · span</div><div className="num mt-1 text-xl font-semibold">{forward.aggregate.max_drawdown_pct_compounded}% · {forward.aggregate.span_days ?? 0}d</div></div>
              </div>
              {forward.recent_signals.length > 0 && (
                <p className="mt-2 text-xs text-muted">
                  Latest: {forward.recent_signals.map((x) => `${x.direction} ${humanize(x.status)}${x.r_multiple != null ? ` (${x.r_multiple}R)` : ''}`).join(' · ')}
                </p>
              )}
            </Card>
          )}

          {data.companion ? (
            <Card title="Your open companion trade" subtitle="Live guidance for the plan you declared">
              <div className="flex flex-wrap items-center gap-2">
                <Pill tone={data.companion.direction === 'BUY' ? 'good' : 'bad'}>{data.companion.direction}</Pill>
                <Pill tone={data.companion.support.action.includes('EXIT') ? 'bad' : 'good'}>{humanize(data.companion.support.action)}</Pill>
                {data.companion.support.r_multiple != null && (
                  <span className="num text-sm font-semibold">{data.companion.support.r_multiple}R</span>
                )}
              </div>
              <p className="mt-1.5 text-sm text-muted">{data.companion.support.headline}</p>
            </Card>
          ) : (
            <Card title="Companion" subtitle="No open plan on this symbol">
              <p className="text-xs text-muted">
                Declare your trade in <span className="font-medium text-fg">Trade Companion</span> and its live guidance appears here too.
              </p>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}

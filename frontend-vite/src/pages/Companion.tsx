import { useCallback, useEffect, useState } from 'react';
import { HeartHandshake, RefreshCw } from 'lucide-react';
import { apiGet, apiPost } from '../lib/api';
import { INSTRUMENTS, dateTime, humanize, price } from '../lib/format';
import { Card, Empty, ErrorBlock, PageHeader, Pill, Segmented } from '../components/ui';
import type { ApiError } from '../lib/api';
import type { Tone } from '../lib/format';

interface Plan {
  id: string;
  instrument: string;
  timeframe: string;
  direction: string;
  entry_price: number;
  stop_loss: number;
  take_profit: number | null;
  risk_pct: number;
  thesis: string | null;
  status: string;
  exit_price: number | null;
  exit_reason: string | null;
  r_multiple: number | null;
  created_at: string | null;
  closed_at: string | null;
}

interface CheckItem {
  label: string;
  status: string;
  detail: string;
}

interface Support {
  action: string;
  headline: string;
  reasons: string[];
  current_price: number | null;
  r_multiple: number | null;
  distance_to_stop_r: number | null;
  distance_to_target_r: number | null;
  suggested_stop: number | null;
  planned_risk_reward: number | null;
  regime: string | null;
  rsi_14: number | null;
  macro_risk: string | null;
  checklist: CheckItem[];
}

interface SupportResponse {
  plan: Plan;
  support: Support;
  data_note: string | null;
}

interface CompanionEvent {
  id: string;
  action: string;
  headline: string;
  r_multiple: number | null;
  current_price: number | null;
  suggested_stop: number | null;
  created_at: string | null;
}

function guidanceTone(action: string): Tone {
  if (action === 'EXIT_NOW' || action === 'EXIT_CONSIDER') return 'bad';
  if (action === 'PROTECT_PROFITS' || action === 'TAKE_PROFIT_ZONE' || action === 'HOLD_PLAN') return 'good';
  return 'warn';
}

function checkTone(status: string): Tone {
  return status === 'good' ? 'good' : status === 'bad' ? 'bad' : 'warn';
}

const inputCls =
  'w-full rounded-lg border border-line bg-panel-2 px-3 py-2 text-sm text-fg outline-none focus:border-gold/60';

interface Mt5Pos {
  ticket: number;
  symbol: string;
  type: string;
  volume: number;
  price_open: number;
  price_current: number;
  profit: number;
  swap: number;
}

export default function Companion() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [closedPlans, setClosedPlans] = useState<Plan[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [support, setSupport] = useState<SupportResponse | null>(null);
  const [events, setEvents] = useState<CompanionEvent[]>([]);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [mt5Positions, setMt5Positions] = useState<Mt5Pos[]>([]);

  useEffect(() => {
    let alive = true;
    const loadMt5 = async () => {
      try {
        const p = await apiGet<{ positions: Mt5Pos[] }>('/mt5/positions', { fresh: true });
        if (alive) setMt5Positions(p.positions ?? []);
      } catch {
        /* MT5 panel simply stays empty when bridge is down */
      }
    };
    void loadMt5();
    const t = setInterval(() => void loadMt5(), 10000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  const [instrument, setInstrument] = useState<string>('EUR/USD');
  const [direction, setDirection] = useState<'BUY' | 'SELL'>('BUY');
  const [entry, setEntry] = useState('');
  const [stop, setStop] = useState('');
  const [target, setTarget] = useState('');
  const [riskPct, setRiskPct] = useState('1');
  const [thesis, setThesis] = useState('');

  const loadPlans = useCallback(async () => {
    try {
      const open = await apiGet<{ plans: Plan[] }>('/companion/plans?status=OPEN', { fresh: true });
      const closed = await apiGet<{ plans: Plan[] }>('/companion/plans?status=CLOSED', { fresh: true });
      setPlans(open.plans);
      setClosedPlans(closed.plans);
      setError(null);
      setSelectedId((cur) => cur ?? open.plans[0]?.id ?? null);
    } catch (e) {
      setError(e as ApiError);
    }
  }, []);

  const loadSupport = useCallback(async () => {
    if (!selectedId) return;
    try {
      const s = await apiGet<SupportResponse>(`/companion/plans/${selectedId}/support`, { fresh: true });
      setSupport(s);
      const ev = await apiGet<{ events: CompanionEvent[] }>(`/companion/plans/${selectedId}/events?limit=20`, { fresh: true });
      setEvents(ev.events);
    } catch {
      /* keep last support visible; next poll retries */
    }
  }, [selectedId]);

  useEffect(() => {
    void loadPlans();
  }, [loadPlans]);

  useEffect(() => {
    void loadSupport();
    const t = setInterval(() => void loadSupport(), 30000);
    return () => clearInterval(t);
  }, [loadSupport]);

  async function fillCurrentPrice() {
    setMsg(null);
    try {
      const m = await apiGet<{ current_price: number | null }>(
        `/live/market?instrument=${encodeURIComponent(instrument)}&timeframe=h1&limit=20`,
        { fresh: true },
      );
      if (m.current_price != null) setEntry(String(m.current_price));
      else setMsg('No live price returned (market may be closed) — type your entry price manually.');
    } catch {
      setMsg('Live price unavailable right now (market may be closed) — type your entry price manually.');
    }
  }

  async function createPlan() {
    setBusy(true);
    setMsg(null);
    try {
      const res = await apiPost<{ plan: Plan; message: string }>('/companion/plans', {
        instrument,
        timeframe: 'h1',
        direction,
        entry_price: entry ? Number(entry) : null,
        stop_loss: Number(stop),
        take_profit: target ? Number(target) : null,
        risk_pct: Number(riskPct),
        thesis: thesis || null,
      });
      setSelectedId(res.plan.id);
      setMsg(res.message);
      setStop('');
      setTarget('');
      setThesis('');
      await loadPlans();
    } catch (e) {
      setMsg((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  async function closePlan() {
    if (!support) return;
    if (!window.confirm('Close this trade in Tembo and record the result? This does not touch any broker.')) return;
    setBusy(true);
    try {
      const res = await apiPost<{ plan: Plan; message: string }>(`/companion/plans/${support.plan.id}/close`, {
        exit_price: support.support.current_price ?? undefined,
        reason: 'Closed by trader from Trade Companion',
      });
      setMsg(res.message);
      setSelectedId(null);
      setSupport(null);
      await loadPlans();
    } catch (e) {
      setMsg((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  const sel = support?.plan;
  const sup = support?.support;
  const rBar = (() => {
    if (!sel || !sup || sup.current_price == null || sel.take_profit == null) return null;
    const lo = Math.min(sel.stop_loss, sel.take_profit);
    const hi = Math.max(sel.stop_loss, sel.take_profit);
    const pct = Math.min(100, Math.max(0, ((sup.current_price - lo) / (hi - lo)) * 100));
    return pct;
  })();

  return (
    <div>
      <PageHeader title="Trade Companion" action={
        <button
          onClick={() => { void loadPlans(); void loadSupport(); }}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      }>
        Tembo stays with you through the trade — plan, live R, trend and news checks, and
        hold / protect / exit guidance with reasons. Advisory only: Tembo never places or closes orders.
      </PageHeader>

      {msg && <div className="mb-4 rounded-xl border border-gold/30 bg-gold-soft px-3 py-2.5 text-xs text-fg">{msg}</div>}
      {error && !plans.length && (
        <div className="mb-4"><ErrorBlock error={error} onRetry={() => void loadPlans()} /></div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card title="1 · Declare your trade plan" subtitle="Entry, stop, target and why — Tembo takes it from there">
          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Instrument</label>
              <Segmented options={INSTRUMENTS} value={instrument} onChange={(v) => setInstrument(v)} />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Direction</label>
              <Segmented options={['BUY', 'SELL'] as const} value={direction} onChange={(v) => setDirection(v)} />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Entry price</label>
              <div className="flex gap-2">
                <input className={inputCls} inputMode="decimal" placeholder="Leave empty for live price" value={entry} onChange={(e) => setEntry(e.target.value)} />
                <button onClick={() => void fillCurrentPrice()} className="shrink-0 rounded-lg border border-line-2 px-2.5 text-xs font-medium text-muted hover:text-fg">
                  Use live
                </button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Stop loss</label>
                <input className={inputCls} inputMode="decimal" placeholder="Required" value={stop} onChange={(e) => setStop(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Take profit</label>
                <input className={inputCls} inputMode="decimal" placeholder="Optional" value={target} onChange={(e) => setTarget(e.target.value)} />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Risk (% of account, max 5)</label>
              <input className={inputCls} inputMode="decimal" value={riskPct} onChange={(e) => setRiskPct(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-faint">Your thesis</label>
              <input className={inputCls} placeholder="Why this trade? e.g. breakout + trend up" value={thesis} onChange={(e) => setThesis(e.target.value)} />
            </div>
            <button
              onClick={() => void createPlan()}
              disabled={busy || !stop}
              className="w-full rounded-lg bg-gold px-3 py-2.5 text-sm font-semibold text-ink disabled:opacity-40"
            >
              <HeartHandshake className="mr-1.5 inline h-4 w-4 align-[-2px]" />
              Start companion support
            </button>
            <p className="text-[11px] leading-relaxed text-muted">
              Tembo checks your stop, target, H1 trend/RSI and news risk every 30 seconds while this page is open,
              and tells you plainly when to hold, protect, reduce or exit.
            </p>
          </div>
        </Card>

        <div className="min-w-0 space-y-4 lg:col-span-2">
          <Card title="2 · Your open trades" subtitle="Select a trade — Tembo walks with you until you close it">
            {!plans.length ? (
              <Empty title="No open trade plans yet">
                Declare a plan on the left. When you take a trade (paper, demo, or real — Tembo only tracks the plan
                you type here), Tembo supports you through it instead of just sending a notification.
              </Empty>
            ) : (
              <ul className="space-y-2">
                {plans.map((p) => (
                  <li key={p.id}>
                    <button
                      onClick={() => setSelectedId(p.id)}
                      className={`w-full rounded-xl border px-3 py-2.5 text-left text-sm ${
                        p.id === selectedId ? 'border-gold/50 bg-gold-soft' : 'border-line bg-panel-2 hover:border-line-2'
                      }`}
                    >
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="num font-semibold">{p.instrument}</span>
                        <Pill tone={p.direction === 'BUY' ? 'good' : 'bad'}>{p.direction}</Pill>
                        <span className="text-xs text-muted">Risk {p.risk_pct}%</span>
                        <span className="ml-auto text-[11px] text-faint">{dateTime(p.created_at)}</span>
                      </span>
                      <span className="num mt-1 block text-xs text-muted">
                        Entry {price(p.entry_price, p.instrument)} · Stop {price(p.stop_loss, p.instrument)} · Target {price(p.take_profit, p.instrument)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {sel && sup && (
            <Card title={`Live support — ${sel.instrument} ${sel.direction}`} subtitle={support?.data_note ?? 'Checked against live Deriv data · refreshes every 30 seconds'}>
              <div className="flex flex-wrap items-center gap-2">
                <Pill tone={guidanceTone(sup.action)}>{humanize(sup.action)}</Pill>
                <span className="text-sm font-medium text-fg">{sup.headline}</span>
                {sup.r_multiple != null && (
                  <span className={`num ml-auto text-lg font-semibold ${sup.r_multiple < 0 ? 'text-down' : 'text-up'}`}>
                    {sup.r_multiple > 0 ? '+' : ''}{sup.r_multiple}R
                  </span>
                )}
              </div>

              {rBar != null && (
                <div className="mt-4">
                  <div className="relative h-2 rounded-full bg-panel-2">
                    <div className="absolute inset-y-0 left-0 rounded-full bg-gold/60" style={{ width: `${rBar}%` }} />
                    <div className="absolute top-1/2 h-4 w-1 -translate-y-1/2 rounded bg-fg" style={{ left: `${rBar}%` }} />
                  </div>
                  <div className="num mt-1 flex justify-between text-[11px] text-muted">
                    <span>Stop {sel.stop_loss}</span>
                    <span>Now {sup.current_price ?? '—'}</span>
                    <span>Target {sel.take_profit}</span>
                  </div>
                </div>
              )}

              <ul className="mt-4 space-y-1.5">
                {sup.reasons.map((r, i) => (
                  <li key={i} className="text-sm leading-relaxed text-muted">• {r}</li>
                ))}
              </ul>

              {sup.suggested_stop != null && (
                <div className="mt-3 rounded-xl border border-up/25 bg-up-soft px-3 py-2.5 text-sm text-fg">
                  Suggested stop now: <span className="num font-semibold">{price(sup.suggested_stop, sel.instrument)}</span>
                  <span className="text-muted"> — Tembo suggests it, you move it on your broker.</span>
                </div>
              )}

              <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {sup.checklist.map((c) => (
                  <div key={c.label} className="flex items-center gap-2 rounded-lg border border-line bg-panel-2 px-3 py-2">
                    <Pill tone={checkTone(c.status)}>{c.label}</Pill>
                    <span className="num truncate text-xs text-muted">{c.detail}</span>
                  </div>
                ))}
              </div>

              {sel.thesis && <p className="mt-3 text-xs text-muted">Your thesis: “{sel.thesis}”</p>}

              <button
                onClick={() => void closePlan()}
                disabled={busy || sup.current_price == null}
                className="mt-4 rounded-lg border border-line-2 bg-panel px-3 py-2 text-sm font-medium text-fg hover:border-down/50 disabled:opacity-40"
              >
                Close &amp; record result
              </button>
              {sup.current_price == null && (
                <span className="ml-2 text-xs text-muted">No live price (market closed?) — closing needs an exit price when the market reopens.</span>
              )}
            </Card>
          )}

          {sel && (
            <Card title="Watcher timeline" subtitle="Guidance changes recorded in the background — even while this page was closed">
              {!events.length ? (
                <Empty title="No watcher events yet">
                  The background watcher records the first check and every guidance change here.
                </Empty>
              ) : (
                <ol className="relative space-y-3 border-l border-line pl-4">
                  {events.map((e) => (
                    <li key={e.id} className="relative">
                      <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-panel bg-gold" />
                      <div className="flex flex-wrap items-center gap-2">
                        <Pill tone={guidanceTone(e.action)}>{humanize(e.action)}</Pill>
                        {e.r_multiple != null && <span className="num text-xs text-muted">{e.r_multiple > 0 ? '+' : ''}{e.r_multiple}R</span>}
                        <span className="text-[11px] text-faint">{dateTime(e.created_at)}</span>
                      </div>
                      <p className="mt-0.5 text-xs text-muted">{e.headline}</p>
                    </li>
                  ))}
                </ol>
              )}
            </Card>
          )}

          <Card title="Your MT5 positions (live)" subtitle="Straight from your terminal — declare the same trade above and Tembo guides it">
            {!mt5Positions.length ? (
              <Empty title="No open MT5 positions">Trades you open in MT5 appear here live (refreshes every 10 seconds).</Empty>
            ) : (
              <ul className="divide-y divide-line">
                {mt5Positions.map((p) => (
                  <li key={p.ticket} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                    <span className="num font-semibold">{p.symbol}</span>
                    <Pill tone={p.type === 'BUY' ? 'good' : 'bad'}>{p.type} {p.volume}</Pill>
                    <span className="num text-xs text-muted">{p.price_open} → {p.price_current}</span>
                    <span className={`num ml-auto text-xs font-semibold ${p.profit + p.swap < 0 ? 'text-down' : 'text-up'}`}>
                      {(p.profit + p.swap).toFixed(2)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Closed trades" subtitle="Your companion history — every result counted in R">
            {!closedPlans.length ? (
              <Empty title="Nothing closed yet" />
            ) : (
              <ul className="divide-y divide-line">
                {closedPlans.map((p) => (
                  <li key={p.id} className="flex flex-wrap items-center gap-2 py-2.5 text-sm">
                    <span className="num font-semibold">{p.instrument}</span>
                    <Pill tone={p.direction === 'BUY' ? 'good' : 'bad'}>{p.direction}</Pill>
                    <span className="num text-xs text-muted">
                      {price(p.entry_price, p.instrument)} → {price(p.exit_price, p.instrument)}
                    </span>
                    <span className={`num ml-auto font-semibold ${(p.r_multiple ?? 0) < 0 ? 'text-down' : 'text-up'}`}>
                      {p.r_multiple != null ? `${p.r_multiple > 0 ? '+' : ''}${p.r_multiple}R` : '—'}
                    </span>
                    <span className="w-full truncate text-[11px] text-faint">
                      {p.exit_reason} · {dateTime(p.closed_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

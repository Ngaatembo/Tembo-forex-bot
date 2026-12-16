import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, RefreshCw, ShieldCheck, XCircle } from 'lucide-react';
import { apiGet, apiPost } from '../lib/api';
import type { ApiError } from '../lib/api';
import { humanize, money } from '../lib/format';
import { Card, Pill } from './ui';

interface Mt5Position {
  ticket: number;
  symbol: string;
  type: string;
  volume: number;
  price_open: number;
  price_current: number;
  stop_loss: number;
  take_profit: number;
  profit: number;
  naked?: boolean;
  risk_usd?: number | null;
  source?: string;
  comment?: string;
}

interface RiskGroup {
  symbol: string;
  type: string;
  count: number;
  volume: number;
  risk_usd: number;
  risk_pct: number;
  rule_breach: boolean;
}

interface PositionsPayload {
  positions: Mt5Position[];
  count: number;
  naked_count: number;
  floating_profit: number;
  risk_budget_usd?: number;
  risk_pct_rule?: number;
  risk_by_group?: RiskGroup[];
}

interface ActionResult {
  protected_count?: number;
  closed_count?: number;
  failed_count?: number;
  failed?: { ticket: number; detail: string }[];
}

const btn =
  'inline-flex items-center gap-1.5 rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg';

/**
 * Manage every open MT5 position from the Bot page: see floating profit,
 * attach SL/TP to trades placed by hand in MT5, and close at market —
 * one trade, one symbol, or everything. All actions need the owner PIN
 * and only ever touch the DEMO account.
 */
export default function OpenPositionsCard({
  pin: sharedPin,
  onPinChange,
}: {
  pin?: string;
  onPinChange?: (v: string) => void;
} = {}) {
  const [data, setData] = useState<PositionsPayload | null>(null);
  const [localPin, setLocalPin] = useState('');
  const pin = sharedPin ?? localPin;
  const setPin = onPinChange ?? setLocalPin;
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await apiGet<PositionsPayload>('/mt5/trade/positions', { fresh: true }));
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, []);

  useEffect(() => {
    void load();
    const t = setInterval(() => void load(), 30_000);
    return () => clearInterval(t);
  }, [load]);

  async function act(
    kind: 'protect' | 'close' | 'trail',
    payload: Record<string, unknown>,
    label: string,
  ) {
    if (!pin.trim()) {
      setError('Enter the trade PIN once at the top of this page — every button below uses the same PIN.');
      return;
    }
    setBusy(label);
    setMsg(null);
    setError(null);
    try {
      const res = await apiPost<ActionResult & { actions?: { detail: string }[]; skipped?: { detail: string }[] }>(
        `/mt5/trade/${kind}`,
        { ...payload, pin: pin.trim() },
      );
      if (kind === 'trail') {
        const parts = (res.actions ?? []).map((a) => a.detail);
        const skippedParts = (res.skipped ?? []).map((s) => s.detail);
        setMsg([...parts, ...skippedParts].join(' ') || 'Nothing to trail yet.');
      } else {
        const done = kind === 'protect' ? res.protected_count ?? 0 : res.closed_count ?? 0;
        setMsg(
          `${kind === 'protect' ? 'Protected' : 'Closed'} ${done} position(s)` +
            (res.failed_count ? ` · ${res.failed_count} failed` : '') +
            (res.failed?.[0] ? ` — first failure: ${res.failed[0].detail}` : '') +
            '.',
        );
      }
      void load();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(null);
    }
  }

  function rMultiple(p: Mt5Position): number | null {
    const dist = p.take_profit
      ? Math.abs(p.take_profit - p.price_open) / 2
      : p.stop_loss
        ? Math.abs(p.price_open - p.stop_loss)
        : 0;
    if (!dist) return null;
    const move = p.type === 'BUY' ? p.price_current - p.price_open : p.price_open - p.price_current;
    return move / dist;
  }

  const positions = data?.positions ?? [];

  return (
    <Card
      title="Open MT5 positions — manage them here"
      subtitle="Live from your terminal. Attach stop/target to trades you placed by hand, or close at market. Demo account only."
      action={
        <button onClick={() => void load()} className={btn}>
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      }
    >
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="password"
          inputMode="numeric"
          value={pin}
          onChange={(e) => setPin(e.target.value)}
          placeholder="Trade PIN"
          className="w-32 rounded-lg border border-line-2 bg-panel px-3 py-2 text-sm text-fg outline-none focus:border-gold"
        />
        <button
          onClick={() => void act('protect', {}, 'protect-all')}
          disabled={busy !== null}
          className="inline-flex items-center gap-1.5 rounded-lg border border-good/40 bg-good/10 px-3 py-2 text-xs font-semibold text-good hover:opacity-80 disabled:opacity-50"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          {busy === 'protect-all' ? 'Protecting…' : `Set SL/TP on all unprotected (${data?.naked_count ?? 0})`}
        </button>
        <button
          onClick={() => void act('trail', {}, 'trail-all')}
          disabled={busy !== null || positions.length === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-gold/50 bg-gold-soft px-3 py-2 text-xs font-semibold text-gold hover:opacity-80 disabled:opacity-50"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          {busy === 'trail-all' ? 'Locking…' : 'Lock profit (trail stops)'}
        </button>
        <button
          onClick={() => void act('close', { all_profit: true }, 'close-profit')}
          disabled={busy !== null || positions.length === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-good/40 bg-good/10 px-3 py-2 text-xs font-semibold text-good hover:opacity-80 disabled:opacity-50"
        >
          {busy === 'close-profit' ? 'Closing…' : 'Close profit trades'}
        </button>
        <button
          onClick={() => void act('close', { all_loss: true }, 'close-loss')}
          disabled={busy !== null || positions.length === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-xs font-semibold text-warn hover:opacity-80 disabled:opacity-50"
        >
          {busy === 'close-loss' ? 'Closing…' : 'Close losing trades'}
        </button>
        <button
          onClick={() => {
            if (window.confirm(`Close ALL ${positions.length} open position(s) at market? This cannot be undone.`)) {
              void act('close', { all: true }, 'close-all');
            }
          }}
          disabled={busy !== null || positions.length === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-xs font-semibold text-bad hover:opacity-80 disabled:opacity-50"
        >
          <XCircle className="h-3.5 w-3.5" />
          {busy === 'close-all' ? 'Closing…' : `Close all (${positions.length})`}
        </button>
        <span className="num text-xs text-muted">
          Floating: <span className={(data?.floating_profit ?? 0) >= 0 ? 'text-up' : 'text-down'}>{money(data?.floating_profit)}</span>
        </span>
      </div>

      {!pin.trim() && (
        <p className="mt-2 text-xs font-medium text-warn">
          Type your trade PIN in the box above first (once per session — it stays remembered). Every button on
          this card needs it, and silently does nothing without it.
        </p>
      )}

      {(data?.naked_count ?? 0) > 0 && (
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-bad/40 bg-bad/5 p-3 text-xs text-muted">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-bad" />
          <span>
            <span className="font-semibold text-fg">{data?.naked_count} position(s) have no stop-loss and/or
            take-profit.</span>{' '}
            If price runs against them there is no automatic exit. Press “Set SL/TP on all unprotected” above, or
            close them.
          </span>
        </div>
      )}

      {(data?.risk_by_group ?? []).filter((g) => g.rule_breach).map((g) => (
        <div key={`${g.symbol}-${g.type}`} className="mt-3 flex items-start gap-2 rounded-xl border border-bad/40 bg-bad/5 p-3 text-xs text-muted">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-bad" />
          <span>
            <span className="font-semibold text-fg">
              Risk-cap breach: {g.type} {g.symbol} risks {money(g.risk_usd)} ({g.risk_pct}%) if its stops all
              hit — cap is {money(data?.risk_budget_usd)}.
            </span>{' '}
            Same-direction tickets are one trade: if all stops hit together, this is the loss. Close the excess
            above to get back under your 1% discipline cap.
          </span>
        </div>
      ))}

      {msg && <p className="mt-3 text-xs text-good">{msg}</p>}
      {error && <p className="mt-3 text-xs text-bad">{error}</p>}

      {positions.length === 0 ? (
        <p className="mt-3 text-sm text-muted">No open positions on the demo account right now.</p>
      ) : (
        <div className="mt-3 max-h-80 space-y-1.5 overflow-y-auto pr-1">
          {positions.map((p) => (
            <div key={p.ticket} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-line bg-app/40 px-3 py-2 text-xs">
              <span className="num text-faint">#{p.ticket}</span>
              <Pill tone={p.type === 'BUY' ? 'good' : 'bad'}>{p.type}</Pill>
              <Pill tone={p.source === 'manual' ? 'warn' : 'good'}>{p.source === 'manual' ? 'Manual' : 'Bot'}</Pill>
              <span className="num font-medium text-fg">{p.volume} {p.symbol}</span>
              <span className="num text-muted">
                {humanize(p.symbol)} @{p.price_open} → {p.price_current}
              </span>
              <span className="num text-muted">
                SL {p.stop_loss || '—'} · TP {p.take_profit || '—'}
                {p.risk_usd != null && <> · risk {money(p.risk_usd)}</>}
              </span>
              {p.naked && <Pill tone="bad">No SL/TP</Pill>}
              <span className={`num font-medium ${p.profit >= 0 ? 'text-up' : 'text-down'}`}>{money(p.profit, { sign: true })}</span>
              {(() => {
                const r = rMultiple(p);
                if (r == null) return null;
                const guide =
                  r >= 2
                    ? 'well in profit — Lock profit trails your stop up'
                    : r >= 1
                      ? 'past +1R — Lock profit secures the gain'
                      : r >= 0
                        ? 'in profit — Lock profit secures half the gain'
                        : 'losing — stop intact, no panic needed';
                return (
                  <>
                    <span className={`num ${r >= 1 ? 'text-gold' : 'text-faint'}`}>
                      {r >= 0 ? '+' : ''}
                      {r.toFixed(2)}R
                    </span>
                    <span className="text-faint">{guide}</span>
                  </>
                );
              })()}
              <span className="ml-auto flex flex-wrap gap-1.5">
                {p.naked && (
                  <button
                    onClick={() => void act('protect', { ticket: p.ticket }, `protect-${p.ticket}`)}
                    disabled={busy !== null}
                    className="rounded-md border border-good/40 px-2 py-1 font-medium text-good hover:opacity-80 disabled:opacity-50"
                  >
                    {busy === `protect-${p.ticket}` ? '…' : 'Set SL/TP'}
                  </button>
                )}
                <button
                  onClick={() => void act('trail', { ticket: p.ticket }, `trail-${p.ticket}`)}
                  disabled={busy !== null}
                  className="rounded-md border border-gold/50 px-2 py-1 font-medium text-gold hover:opacity-80 disabled:opacity-50"
                  title="Move the stop to lock in profit: breakeven at +1R, +1R locked at +2R, trailing after"
                >
                  {busy === `trail-${p.ticket}` ? '…' : 'Lock profit'}
                </button>
                <button
                  onClick={() => void act('close', { ticket: p.ticket, fraction: 0.5 }, `half-${p.ticket}`)}
                  disabled={busy !== null}
                  className="rounded-md border border-line-2 px-2 py-1 font-medium text-muted hover:text-fg disabled:opacity-50"
                  title="Close half the volume now, let the rest run"
                >
                  {busy === `half-${p.ticket}` ? '…' : 'Take 50%'}
                </button>
                <button
                  onClick={() => void act('close', { ticket: p.ticket }, `close-${p.ticket}`)}
                  disabled={busy !== null}
                  className="rounded-md border border-bad/40 px-2 py-1 font-medium text-bad hover:opacity-80 disabled:opacity-50"
                >
                  {busy === `close-${p.ticket}` ? '…' : 'Close'}
                </button>
              </span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

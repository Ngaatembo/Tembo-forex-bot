import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, RefreshCw, ShieldCheck, Zap } from 'lucide-react';
import { apiGet, apiPost } from '../lib/api';
import type { ApiError } from '../lib/api';
import { humanize, money, price } from '../lib/format';
import { Card, KV, Notice, Pill } from './ui';

interface Proposal {
  available: boolean;
  instrument?: string;
  reason?: string;
  direction?: 'BUY' | 'SELL';
  volume?: number;
  entry?: number;
  stop_loss?: number;
  take_profit?: number | null;
  risk_usd?: number;
  risk_pct?: number;
  quantity?: number;
  total_volume?: number;
  total_risk_usd?: number;
  total_risk_pct?: number;
  risk_budget_usd?: number;
  existing_risk_usd?: number;
  expires_in_seconds?: number;
  token?: string;
  account?: { login: number; balance: number; trade_mode?: string };
  strategy?: { name?: string; reason?: string; evidence_note?: string } | null;
}

interface ConfirmResult {
  status: string;
  ticket: number | null;
  fill_price: number | null;
  volume: number | null;
  direction: string;
  instrument: string;
  stop_loss: number | null;
  take_profit: number | null;
  companion_plan_id?: string | null;
  companion_note?: string | null;
  tickets?: (number | null)[];
  quantity_filled?: number;
  quantity_requested?: number;
  partial?: boolean;
  account: { login: number; trade_mode: string; balance: number };
}

const btn =
  'inline-flex items-center gap-1.5 rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg';

/**
 * One-click demo execution for a live Bot-briefing signal (e.g. GBP/USD
 * Donchian SELL). Renders nothing until Tembo has a confirmable signal for
 * the selected instrument, so the button only ever appears when there is
 * something to place. Demo account only, owner PIN required.
 */
function useCandleCountdown() {
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const d = new Date(nowMs);
  const secs = 3600 - (d.getUTCMinutes() * 60 + d.getUTCSeconds());
  return `${String(Math.floor(secs / 60)).padStart(2, '0')}:${String(secs % 60).padStart(2, '0')}`;
}

export default function SignalTradeCard({
  instrument,
  pin: sharedPin,
  onPinChange,
}: {
  instrument: string;
  pin?: string;
  onPinChange?: (v: string) => void;
}) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filled, setFilled] = useState<ConfirmResult | null>(null);
  const [localPin, setLocalPin] = useState('');
  const pin = sharedPin ?? localPin;
  const setPin = onPinChange ?? setLocalPin;
  const [qty, setQty] = useState(1);
  const countdown = useCandleCountdown();

  const load = useCallback(async () => {
    try {
      const p = await apiGet<Proposal>(
        `/mt5/trade/briefing-proposal?instrument=${encodeURIComponent(instrument)}&quantity=${qty}`,
        { fresh: true },
      );
      setProposal(p);
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, [instrument, qty]);

  useEffect(() => {
    setFilled(null);
    setPin('');
    void load();
    const t = setInterval(() => void load(), 60_000);
    return () => clearInterval(t);
  }, [load]);

  async function confirm() {
    if (!proposal?.token) return;
    if (!pin.trim()) {
      setError('Enter the trade PIN to confirm.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiPost<ConfirmResult>('/mt5/trade/briefing-confirm', {
        token: proposal.token,
        pin: pin.trim(),
      });
      setFilled(res);
      setPin('');
      void load();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  if (!filled && (!proposal || !proposal.available)) {
    // Nothing confirmable: stay silent (the briefing above already explains
    // why), except when a position already blocks a fresh signal.
    if (proposal?.reason?.includes('already open')) {
      return (
        <Card title="Demo trade blocked" subtitle="A position is already open on this symbol">
          <Notice tone="warn">{proposal.reason}</Notice>
        </Card>
      );
    }
    return null;
  }

  return (
    <Card
      title={`Place this ${instrument} signal on demo?`}
      subtitle="One press sends the order to your MT5 demo account with stop + target attached. Tembo then guides the trade live (profit/loss in R)."
      action={
        <button onClick={() => void load()} className={btn}>
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      }
    >
      {filled ? (
        <div className="rounded-xl border border-good/40 bg-good/5 p-3 text-sm">
          <div className="flex items-center gap-2 font-medium text-fg">
            <CheckCircle2 className="h-4 w-4 text-good" />
            {filled.direction} {filled.volume} lots × {filled.quantity_filled ?? 1} order
            {(filled.quantity_filled ?? 1) === 1 ? '' : 's'} {filled.instrument} filled at{' '}
            {price(filled.fill_price, filled.instrument)}
          </div>
          <p className="mt-1 text-xs text-muted">
            Ticket{(filled.tickets?.length ?? 0) > 1 ? 's' : ''} {(filled.tickets ?? [filled.ticket]).join(', ')} · stop {price(filled.stop_loss, filled.instrument)} · target{' '}
            {price(filled.take_profit, filled.instrument)} · demo account {filled.account.login}
          </p>
          <p className="mt-1 text-xs text-muted">
            {filled.companion_plan_id
              ? 'Tembo is now guiding this trade — watch its R-multiple and HOLD/PROTECT/EXIT guidance below and in Trade Companion.'
              : filled.companion_note || 'Check MT5 for the open position.'}
          </p>
        </div>
      ) : proposal?.available ? (
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Zap className="h-4 w-4 text-gold" />
            <Pill tone={proposal.direction === 'BUY' ? 'good' : 'bad'}>{proposal.direction}</Pill>
            <span className="num text-lg font-semibold">{proposal.volume} lots</span>
            <span className="text-xs text-muted">
              {proposal.instrument} · {humanize(proposal.strategy?.name ?? 'bot briefing')} · {proposal.risk_pct}% risk
            </span>
          </div>
          <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
            <KV k="Entry (approx)" v={<span className="num">{price(proposal.entry, proposal.instrument)}</span>} />
            <KV k="Stop-loss" v={<span className="num text-bad">{price(proposal.stop_loss, proposal.instrument)}</span>} />
            <KV k="Take-profit (2R)" v={<span className="num text-good">{price(proposal.take_profit, proposal.instrument)}</span>} />
            <KV k="Risk if stopped" v={<span className="num">{money(proposal.risk_usd)}</span>} />
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-muted">Number of trades for this signal (type 1–10):</span>
            <input
              type="number"
              min={1}
              max={10}
              value={qty}
              onChange={(e) => {
                const n = parseInt(e.target.value, 10);
                if (!Number.isNaN(n)) setQty(Math.max(1, Math.min(10, n)));
              }}
              className="num w-16 rounded-lg border border-line-2 bg-panel px-2 py-1.5 text-sm text-fg outline-none focus:border-gold"
            />
            <span className="text-xs text-muted">
              = {proposal.total_volume} lots total · risk {money(proposal.total_risk_usd)} ({proposal.total_risk_pct}% if
              all stopped). Each order risks {proposal.risk_pct}% — ×{proposal.quantity ?? qty} multiplies profit
              <span className="text-fg"> and loss</span> by the same factor. Hard cap {money(proposal.risk_budget_usd)}{' '}
              (1% discipline rule) per direction, counting what you already hold.
              {(proposal.existing_risk_usd ?? 0) > 0 &&
                ` Already open in this direction: ${money(proposal.existing_risk_usd)} at risk, counted inside the cap.`}{' '}
              (One-pair rule: bot orders run on USD/JPY only until the forward test has real statistics.)
            </span>
          </div>
          {proposal.strategy?.evidence_note && (
            <p className="mt-2 text-xs leading-relaxed text-muted">{proposal.strategy.evidence_note}</p>
          )}
          <p className="num mt-2 text-xs text-muted">
            ⏱ Entry window closes in <span className="font-semibold text-gold">{countdown}</span> (next H1 candle
            close) — after that this signal expires. Enter early, never chase a stale signal.
          </p>
          <p className="mt-2 flex items-center gap-1.5 text-xs text-muted">
            <ShieldCheck className="h-3.5 w-3.5 text-good" />
            Demo account {proposal.account?.login} only · balance {money(proposal.account?.balance)} · confirm within{' '}
            {proposal.expires_in_seconds}s or this proposal expires.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <input
              type="password"
              inputMode="numeric"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              placeholder="Trade PIN"
              className="w-32 rounded-lg border border-line-2 bg-panel px-3 py-2 text-sm text-fg outline-none focus:border-gold"
            />
            <button
              onClick={() => void confirm()}
              disabled={busy}
              className="inline-flex items-center gap-2 rounded-lg bg-gold px-4 py-2 text-sm font-semibold text-black hover:opacity-90 disabled:opacity-50"
            >
              <Zap className="h-4 w-4" />
              {busy
                ? 'Sending to MT5…'
                : `Place ${proposal.direction} ${proposal.total_volume ?? proposal.volume} lots on demo${(proposal.quantity ?? qty) > 1 ? ` (${proposal.quantity} orders)` : ''}`}
            </button>
          </div>
          <p className="mt-2 text-xs text-muted">
            Mt5 attaches the stop and target at your broker, so the exit is managed even if this page closes.
            Family logins can see this card but need the owner's PIN to place it.
          </p>
        </div>
      ) : null}
      {error && <p className="mt-3 text-xs text-bad">{error}</p>}
    </Card>
  );
}

import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, RefreshCw, Zap } from 'lucide-react';
import { apiGet, apiPost } from '../lib/api';
import type { ApiError } from '../lib/api';
import { money, price } from '../lib/format';
import { Card, KV, Pill } from '../components/ui';

interface Watch {
  lookback: number;
  channel_high: number;
  channel_low: number;
  current_price: number;
  distance_to_high: number;
  distance_to_low: number;
  position: 'above' | 'below' | 'inside';
  next_close_utc: string;
}

interface Proposal {
  available: boolean;
  instrument?: string;
  mt5_symbol?: string;
  reason?: string;
  watch?: Watch | null;
  direction?: 'BUY' | 'SELL';
  volume?: number;
  entry?: number;
  stop_loss?: number;
  take_profit?: number | null;
  risk_usd?: number;
  risk_pct?: number;
  expires_in_seconds?: number;
  token?: string;
  account?: {
    login: number;
    server?: string;
    balance: number;
    equity?: number;
    currency: string;
    trade_mode: string;
  };
  context?: { regime?: string | null; current_price?: number | null };
}

interface ConfirmResult {
  status: string;
  order_id: string;
  ticket: number | null;
  fill_price: number | null;
  volume: number | null;
  direction: string;
  instrument: string;
  stop_loss: number | null;
  take_profit: number | null;
  account: { login: number; trade_mode: string; balance: number };
}

interface OrderRow {
  id: string;
  created_at: string | null;
  status: string;
  instrument: string;
  direction: string;
  volume: number;
  entry_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  ticket: number | null;
  fill_price: number | null;
  detail: string | null;
}

const btn =
  'inline-flex items-center gap-1.5 rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg';

export default function DemoTradeCard({
  pin: sharedPin,
  onPinChange,
}: {
  pin?: string;
  onPinChange?: (v: string) => void;
} = {}) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filled, setFilled] = useState<ConfirmResult | null>(null);
  const [localPin, setLocalPin] = useState('');
  const pin = sharedPin ?? localPin;
  const setPin = onPinChange ?? setLocalPin;

  const load = useCallback(async () => {
    try {
      const [p, o] = await Promise.all([
        apiGet<Proposal>('/mt5/trade/proposal', { fresh: true }),
        apiGet<{ orders: OrderRow[] }>('/mt5/trade/orders', { fresh: true }).catch(() => ({ orders: [] })),
      ]);
      setProposal(p);
      setOrders(o.orders);
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, []);

  useEffect(() => {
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
      const res = await apiPost<ConfirmResult>('/mt5/trade/confirm', { token: proposal.token, pin: pin.trim() });
      setFilled(res);
      setPin('');
      setProposal({ available: false, reason: 'Trade placed. Waiting for the next signal.' });
      void load();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Demo trade — one click"
      subtitle="Tembo proposes; you confirm. Demo account only, never real money."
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
            {filled.direction} {filled.volume} lots {filled.instrument} filled at{' '}
            {price(filled.fill_price, filled.instrument)}
          </div>
          <p className="mt-1 text-xs text-muted">
            Ticket {filled.ticket} · stop {price(filled.stop_loss, filled.instrument)} · target{' '}
            {price(filled.take_profit, filled.instrument)} · account {filled.account.login} balance{' '}
            {money(filled.account.balance)}
          </p>
        </div>
      ) : !proposal ? (
        <p className="text-sm text-muted">Checking the current USD/JPY breakout signal…</p>
      ) : !proposal.available ? (
        <div>
          <div className="flex items-start gap-2 text-sm text-muted">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />
            <span>{proposal.reason || 'No trade to propose right now.'}</span>
          </div>
          {proposal.watch && (
            <div className="mt-3 rounded-xl border border-line bg-app/40 p-3">
              <p className="text-xs font-medium text-fg">
                {proposal.instrument} · watching the {proposal.watch.lookback}-bar channel
              </p>
              <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs sm:grid-cols-4">
                <KV k="Now" v={<span className="num">{price(proposal.watch.current_price, proposal.instrument)}</span>} />
                <KV k="Break-up level" v={<span className="num text-good">{price(proposal.watch.channel_high, proposal.instrument)}</span>} />
                <KV k="Break-down level" v={<span className="num text-bad">{price(proposal.watch.channel_low, proposal.instrument)}</span>} />
                <KV
                  k="Nearest trigger"
                  v={
                    <span className="num">
                      {proposal.watch.distance_to_high <= proposal.watch.distance_to_low
                        ? `${price(proposal.watch.distance_to_high, proposal.instrument)} below buy level`
                        : `${price(proposal.watch.distance_to_low, proposal.instrument)} above sell level`}
                    </span>
                  }
                />
              </div>
              <p className="mt-2 text-xs text-muted">
                Tembo checks at the next H1 close ({new Date(proposal.watch.next_close_utc).toLocaleTimeString()}).
                A <span className="text-fg">buy</span> needs that candle to close above{' '}
                {price(proposal.watch.channel_high, proposal.instrument)}; a <span className="text-fg">sell</span> needs a
                close below {price(proposal.watch.channel_low, proposal.instrument)}. Right now price is{' '}
                {proposal.watch.position === 'inside' ? 'inside the channel' : `${proposal.watch.position} it`}, so there
                is nothing to confirm.
              </p>
            </div>
          )}
        </div>
      ) : (
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Zap className="h-4 w-4 text-gold" />
            <Pill tone={proposal.direction === 'BUY' ? 'good' : 'bad'}>{proposal.direction}</Pill>
            <span className="num text-lg font-semibold">{proposal.volume} lots</span>
            <span className="text-xs text-muted">
              {proposal.instrument} · {proposal.risk_pct}% risk
            </span>
          </div>
          <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
            <KV k="Entry" v={<span className="num">{price(proposal.entry, proposal.instrument)}</span>} />
            <KV k="Stop" v={<span className="num text-bad">{price(proposal.stop_loss, proposal.instrument)}</span>} />
            <KV k="Target" v={<span className="num text-good">{price(proposal.take_profit, proposal.instrument)}</span>} />
            <KV k="Risk" v={<span className="num">{money(proposal.risk_usd)}</span>} />
          </div>
          <p className="mt-3 text-xs text-muted">
            Demo account {proposal.account?.login} · balance {money(proposal.account?.balance)} ·{' '}
            {proposal.account?.trade_mode}. Confirm within {proposal.expires_in_seconds}s or the proposal expires.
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
              {busy ? 'Sending to MT5…' : `Confirm ${proposal.direction} ${proposal.volume} lots on demo`}
            </button>
          </div>
          <p className="mt-2 text-xs text-muted">
            The PIN is the owner's. Family logins can see this card but cannot place the order without it.
          </p>
        </div>
      )}

      {error && <p className="mt-3 text-xs text-bad">{error}</p>}

      {orders.length > 0 && (
        <div className="mt-4 border-t border-line pt-3">
          <p className="text-xs font-medium text-muted">Recent confirmed orders</p>
          <ul className="mt-2 space-y-1 text-xs">
            {orders.slice(0, 5).map((o) => (
              <li key={o.id} className="flex flex-wrap items-center gap-2 text-muted">
                <Pill tone={o.status === 'FILLED' ? 'good' : 'bad'}>{o.status}</Pill>
                <span className="text-fg">
                  {o.direction} {o.volume} {o.instrument}
                </span>
                <span className="num">@ {price(o.fill_price, o.instrument)}</span>
                {o.ticket ? <span>ticket {o.ticket}</span> : null}
                {o.detail ? <span>· {o.detail}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

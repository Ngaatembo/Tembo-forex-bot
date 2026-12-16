import { useCallback, useEffect, useState } from 'react';
import { Bot, OctagonX, Play, RefreshCw } from 'lucide-react';
import { apiGet, apiPost } from '../lib/api';
import type { ApiError } from '../lib/api';
import { Pill } from './ui';
import { Card } from './ui';

interface AutoStatus {
  enabled: boolean;
  configured: boolean;
  demo_execution_enabled: boolean;
  primary_instrument: string;
  last_check_at: string | null;
  last_action: string;
  placed_count: number;
  last_ticket: number | null;
  note: string;
  recent_actions?: string[];
  today_realized_usd?: number | null;
  daily_halt_active?: boolean;
  auto_quantity?: number;
  entry_window?: { start_hour: number; end_hour: number; in_window: boolean };
}

function useCandleCountdown() {
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const d = new Date(nowMs);
  const secs = 3600 - (d.getUTCMinutes() * 60 + d.getUTCSeconds());
  const mm = String(Math.floor(secs / 60)).padStart(2, '0');
  const ss = String(secs % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

const btn =
  'inline-flex items-center gap-1.5 rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg';

/**
 * Stage-3 demo automation control: Tembo places one demo order per fresh
 * primary-pair signal on its own. The owner grants it once (PIN) and can
 * stop it instantly here. Demo account only, hard caps always apply.
 */
export default function AutoTradeCard({
  pin: sharedPin,
  onPinChange,
}: {
  pin?: string;
  onPinChange?: (v: string) => void;
} = {}) {
  const [status, setStatus] = useState<AutoStatus | null>(null);
  const [localPin, setLocalPin] = useState('');
  const pin = sharedPin ?? localPin;
  const setPin = onPinChange ?? setLocalPin;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const countdown = useCandleCountdown();
  const [winStart, setWinStart] = useState('07:00');
  const [winEnd, setWinEnd] = useState('19:00');
  useEffect(() => {
    if (status?.entry_window) {
      setWinStart(`${String(status.entry_window.start_hour).padStart(2, '0')}:00`);
      setWinEnd(`${String(status.entry_window.end_hour).padStart(2, '0')}:00`);
    }
  }, [status?.entry_window?.start_hour, status?.entry_window?.end_hour]);

  async function setEntryWindow() {
    if (!pin.trim()) {
      setError('Type the trade PIN in this card first — it grants or stops the automation.');
      return;
    }
    const start = parseInt(winStart.split(':')[0], 10);
    const end = parseInt(winEnd.split(':')[0], 10);
    if (Number.isNaN(start) || Number.isNaN(end) || start >= end) {
      setError('Entry window needs start before end (e.g. 07:00 to 19:00 UTC). Use 00:00–24:00 for all day — end 24:00 not allowed by time inputs, pick 23:00 + 1h grace or leave 00:00–23:00.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiPost<AutoStatus>('/mt5/trade/auto/toggle', {
        entry_window_start: start,
        entry_window_end: end,
        pin: pin.trim(),
      });
      setStatus(res);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  const load = useCallback(async () => {
    try {
      setStatus(await apiGet<AutoStatus>('/mt5/trade/auto/status', { fresh: true }));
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

  async function setQuantity(n: number) {
    if (!pin.trim()) {
      setError('Type the trade PIN in this card first — it grants or stops the automation.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiPost<AutoStatus>('/mt5/trade/auto/toggle', { quantity: n, pin: pin.trim() });
      setStatus(res);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  async function toggle(enabled: boolean) {
    if (!pin.trim()) {
      setError('Type the trade PIN in this card first — it grants or stops the automation.');
      return;
    }
    if (
      enabled &&
      !window.confirm(
        `Enable demo automation? Tembo will place ONE ${status?.primary_instrument ?? 'USD/JPY'} demo order per fresh signal, with stop/target attached, 0.5% risk each, 1% total cap. You can stop it any time here.`,
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiPost<AutoStatus>('/mt5/trade/auto/toggle', { enabled, pin: pin.trim() });
      setStatus(res);
      if (!enabled) setPin('');
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  const enabled = status?.enabled ?? false;

  return (
    <Card
      title="Auto-trader — Tembo works while you watch"
      subtitle="When ON, Tembo checks every minute and places demo orders itself on fresh signals across its tracked pairs — you oversee, it executes. Demo account only."
      action={
        <button onClick={() => void load()} className={btn}>
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      }
    >
      <div className="flex flex-wrap items-center gap-2">
        <Bot className={`h-5 w-5 ${enabled ? 'text-gold' : 'text-faint'}`} />
        <Pill tone={enabled ? 'good' : 'muted'}>{enabled ? 'ON — placing demo orders itself' : 'OFF — manual confirm only'}</Pill>
        <span className="text-xs text-muted">
          Primary pair {status?.primary_instrument ?? 'USD/JPY'} · placed by auto-trader: {status?.placed_count ?? 0}
          {status?.last_ticket ? ` · last ticket ${status.last_ticket}` : ''}
        </span>
      </div>

      <p className="mt-2 text-xs leading-relaxed text-muted">{status?.note}</p>
      {status?.daily_halt_active && (
        <p className="mt-1.5">
          <Pill tone="bad">Daily-loss halt active — no new auto trades today</Pill>
        </p>
      )}
      {status?.today_realized_usd != null && (
        <p className="num mt-1.5 text-xs text-muted">
          Realized today: <span className={status.today_realized_usd >= 0 ? 'text-up' : 'text-down'}>${status.today_realized_usd.toFixed(2)}</span>
          {' '}· auto-trail locks profits on open trades every minute
        </p>
      )}
      {status?.last_action && <p className="mt-1.5 text-xs text-fg">{status.last_action}</p>}
      {(status?.recent_actions?.length ?? 0) > 1 && (
        <ul className="mt-1.5 space-y-0.5 text-[11px] text-faint">
          {status!.recent_actions!.slice(1, 5).map((a, i) => (
            <li key={i}>· {a}</li>
          ))}
        </ul>
      )}
      {status?.last_check_at && (
        <p className="mt-0.5 text-[11px] text-faint">
          Last check {new Date(status.last_check_at).toLocaleTimeString()} · every {status ? '' : ''}minute · refuses to
          stack while a position/plan is open on the pair
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-muted">Number of trades per signal (type 1–10):</span>
        <input
          type="number"
          min={1}
          max={10}
          defaultValue={status?.auto_quantity ?? 2}
          key={status?.auto_quantity ?? 2}
          onBlur={(e) => {
            const n = parseInt(e.target.value, 10);
            if (!Number.isNaN(n)) void setQuantity(Math.max(1, Math.min(10, n)));
          }}
          className="num w-16 rounded-lg border border-line-2 bg-panel px-2 py-1.5 text-sm text-fg outline-none focus:border-gold"
        />
        <span className="text-xs text-muted">each order 0.5% risk, total capped at 1% per direction — Tembo caps the count to fit the cap</span>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="num text-sm font-semibold text-gold">⏱ {countdown}</span>
        <span className="text-xs text-muted">to next H1 candle close (new signal chance)</span>
        <Pill tone={status?.entry_window?.in_window ? 'good' : 'warn'}>
          {status?.entry_window
            ? status.entry_window.in_window
              ? `Entry window OPEN (${String(status.entry_window.start_hour).padStart(2, '0')}:00–${String(status.entry_window.end_hour).padStart(2, '0')}:00 UTC)`
              : `Entry window CLOSED (${String(status.entry_window.start_hour).padStart(2, '0')}:00–${String(status.entry_window.end_hour).padStart(2, '0')}:00 UTC)`
            : 'Entry window loading…'}
        </Pill>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-muted">Only enter trades between</span>
        <input
          type="time"
          value={winStart}
          onChange={(e) => setWinStart(e.target.value)}
          className="num rounded-lg border border-line-2 bg-panel px-2 py-1.5 text-sm text-fg outline-none focus:border-gold"
        />
        <span className="text-xs text-muted">and</span>
        <input
          type="time"
          value={winEnd}
          onChange={(e) => setWinEnd(e.target.value)}
          className="num rounded-lg border border-line-2 bg-panel px-2 py-1.5 text-sm text-fg outline-none focus:border-gold"
        />
        <span className="text-xs text-muted">UTC</span>
        <button
          onClick={() => void setEntryWindow()}
          disabled={busy}
          className="rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg disabled:opacity-50"
        >
          Set entry times
        </button>
        <span className="text-[11px] text-faint">00:00–23:00 ≈ all day. Manual Place button is never window-blocked — this governs auto entries.</span>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <input
          type="password"
          inputMode="numeric"
          value={pin}
          onChange={(e) => setPin(e.target.value)}
          placeholder="Trade PIN"
          className="w-32 rounded-lg border border-line-2 bg-panel px-3 py-2 text-sm text-fg outline-none focus:border-gold"
        />
        {enabled ? (
          <button
            onClick={() => void toggle(false)}
            disabled={busy}
            className="inline-flex items-center gap-2 rounded-lg border border-bad/50 bg-bad/10 px-4 py-2 text-sm font-semibold text-bad hover:opacity-80 disabled:opacity-50"
          >
            <OctagonX className="h-4 w-4" />
            {busy ? 'Stopping…' : 'STOP auto-trader (kill switch)'}
          </button>
        ) : (
          <button
            onClick={() => void toggle(true)}
            disabled={busy}
            className="inline-flex items-center gap-2 rounded-lg bg-gold px-4 py-2 text-sm font-semibold text-black hover:opacity-90 disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {busy ? 'Starting…' : 'Enable auto-trader (demo)'}
          </button>
        )}
      </div>
      <p className="mt-2 text-xs text-muted">
        Stopping it does not close open trades — use Close / Lock profit below for those. Every auto order is written
        to the audit trail (Recent confirmed orders) with “AUTO” in its detail.
      </p>
      {error && <p className="mt-2 text-xs text-bad">{error}</p>}
    </Card>
  );
}

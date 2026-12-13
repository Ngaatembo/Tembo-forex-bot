import { useEffect, useState } from 'react';
import { Terminal } from 'lucide-react';
import { apiGet } from '../lib/api';
import { dateTime, humanize, money } from '../lib/format';
import { Card, Empty, KV, Notice, PageHeader, Pill, Stat } from '../components/ui';

interface Mt5Account {
  login: number;
  server: string;
  name: string;
  currency: string;
  balance: number;
  equity: number;
  margin: number;
  margin_free: number;
  margin_level: number | null;
  leverage: number;
  trade_mode: string;
  trade_allowed: boolean;
}

interface Mt5Status {
  status: string;
  terminal_connected: boolean;
  detail?: string | null;
  setup_hint?: string;
  account?: Mt5Account | null;
  read_only: boolean;
}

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
  swap: number;
  comment: string;
  time: number;
}

export default function Mt5() {
  const [status, setStatus] = useState<Mt5Status | null>(null);
  const [positions, setPositions] = useState<Mt5Position[]>([]);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const s = await apiGet<Mt5Status>('/mt5/status', { fresh: true });
        if (!alive) return;
        setStatus(s);
        if (s.terminal_connected) {
          const p = await apiGet<{ positions: Mt5Position[] }>('/mt5/positions', { fresh: true });
          if (alive) setPositions(p.positions ?? []);
        } else {
          setPositions([]);
        }
        setUpdatedAt(new Date().toISOString());
      } catch {
        if (alive) setStatus({ status: 'unavailable', terminal_connected: false, read_only: true, detail: 'Tembo backend unreachable' });
      }
    };
    void load();
    const t = setInterval(() => void load(), 10000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  const a = status?.account ?? null;
  const connected = !!status?.terminal_connected;

  return (
    <div>
      <PageHeader title="MT5 alongside Tembo" action={updatedAt ? <span className="text-xs text-faint">Updated {dateTime(updatedAt)}</span> : undefined}>
        Your MetaTrader 5 terminal, mirrored read-only inside Tembo — live account and open positions
        next to your Trade Companion guidance. Tembo cannot place, modify or close orders through MT5.
      </PageHeader>

      {!status ? (
        <Notice tone="info">Connecting to the MT5 bridge…</Notice>
      ) : !connected ? (
        <Notice tone="warn">
          <span className="font-medium">MT5 is not connected yet.</span>{' '}
          {status.detail || status.setup_hint || 'Start the bridge beside your logged-in MT5 terminal.'}
          <span className="mt-1 block text-[11px]">
            Setup: 1) Install MT5 from your broker and log in (demo first is fine). 2) Run <span className="num">bridge\start-mt5-bridge.ps1</span> on this PC.
            3) Tembo picks it up automatically — this page refreshes every 10 seconds.
          </span>
        </Notice>
      ) : (
        <div className="space-y-4">
          <section className="rounded-2xl border border-line bg-panel p-4 sm:p-5">
            <div className="flex flex-wrap items-center gap-2">
              <Terminal className="h-4 w-4 text-gold" />
              <span className="text-sm font-semibold text-fg">{a?.server ?? 'MT5'} · #{a?.login}</span>
              {a?.trade_mode === 'REAL' ? (
                <Pill tone="bad">REAL account — read-only mirror</Pill>
              ) : (
                <Pill tone="good">{humanize(a?.trade_mode ?? 'DEMO')} account</Pill>
              )}
              <Pill tone="info">Read-only · no order execution</Pill>
            </div>
            {a && (
              <div className="mt-4 grid grid-cols-2 gap-5 sm:grid-cols-4">
                <Stat label="Balance" value={money(a.balance)} sub={a.currency} tone="gold" />
                <Stat label="Equity" value={money(a.equity)} sub={a.currency} tone={a.equity >= a.balance ? 'up' : 'down'} />
                <Stat label="Free margin" value={money(a.margin_free)} sub={a.margin_level != null ? `Level ${a.margin_level.toFixed(0)}%` : undefined} />
                <Stat label="Floating P&L" value={positions.length ? money(positions.reduce((s, p) => s + p.profit + p.swap, 0), { sign: true }) : money(a.equity - a.balance, { sign: true })} />
              </div>
            )}
          </section>

          <Card title="Live MT5 positions" subtitle="Straight from your terminal · refreshes every 10 seconds" pad={false}>
            {!positions.length ? (
              <div className="p-4">
                <Empty title="No open MT5 positions">Trades you open in MT5 will appear here live, alongside your companion plans.</Empty>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-xs">
                  <thead>
                    <tr className="text-left text-[10px] uppercase tracking-wider text-faint">
                      <th className="px-4 py-2 font-medium sm:px-5">Symbol</th>
                      <th className="px-2 py-2 font-medium">Side</th>
                      <th className="px-2 py-2 text-right font-medium">Volume</th>
                      <th className="px-2 py-2 text-right font-medium">Open → Now</th>
                      <th className="px-2 py-2 text-right font-medium">SL / TP</th>
                      <th className="px-4 py-2 text-right font-medium sm:px-5">Profit</th>
                    </tr>
                  </thead>
                  <tbody>
                    {positions.map((p) => (
                      <tr key={p.ticket} className="border-t border-line">
                        <td className="px-4 py-2.5 sm:px-5">
                          <span className="num font-medium">{p.symbol}</span>
                          <span className="block text-[10px] text-faint">#{p.ticket} · {dateTime(new Date(p.time * 1000).toISOString())}</span>
                        </td>
                        <td className="px-2 py-2.5"><Pill tone={p.type === 'BUY' ? 'good' : 'bad'}>{p.type}</Pill></td>
                        <td className="num px-2 py-2.5 text-right">{p.volume}</td>
                        <td className="num whitespace-nowrap px-2 py-2.5 text-right">
                          {p.price_open} → {p.price_current}
                        </td>
                        <td className="num whitespace-nowrap px-2 py-2.5 text-right text-muted">
                          {p.stop_loss || '—'} / {p.take_profit || '—'}
                        </td>
                        <td className={`num whitespace-nowrap px-4 py-2.5 text-right font-medium sm:px-5 ${p.profit + p.swap < 0 ? 'text-down' : 'text-up'}`}>
                          {money(p.profit + p.swap, { sign: true })}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="border-t border-line px-4 py-3 text-[11px] text-muted sm:px-5">
              Tip: declare the same trade in <span className="font-medium text-fg">Trade Companion</span> and Tembo will guide it
              (R multiple, protect/exit) while these MT5 positions show your live broker reality side by side.
            </div>
          </Card>
        </div>
      )}

      {connected && a && (
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Card title="Account details">
            <KV k="Server" v={a.server} />
            <KV k="Login" v={<span className="num">#{a.login}</span>} />
            <KV k="Leverage" v={`1:${a.leverage}`} />
            <KV k="Margin used" v={<span className="num">{money(a.margin)}</span>} />
            <KV k="Trading allowed in terminal" v={a.trade_allowed ? 'Yes' : 'No'} />
          </Card>
          <Card title="How Tembo uses MT5">
            <p className="text-xs leading-relaxed text-muted">
              Read-only mirror: account, equity and open positions stream into Tembo alongside companion
              guidance. Orders stay where you place them — in MT5. The numbers are live from your terminal;
              this login is a broker demo (practice money on the real platform). Connect a funded account
              any time and the same page shows real money — still read-only, still yours to execute.
            </p>
          </Card>
        </div>
      )}
    </div>
  );
}

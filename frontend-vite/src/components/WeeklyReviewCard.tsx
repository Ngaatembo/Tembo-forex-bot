import { useCallback, useEffect, useState } from 'react';
import { BarChart3, RefreshCw } from 'lucide-react';
import { apiGet } from '../lib/api';
import type { ApiError } from '../lib/api';
import { money, num, pct } from '../lib/format';
import { Card, Stat } from './ui';

interface Review {
  days: number;
  closed_deals: number;
  wins: number;
  losses: number;
  win_rate_pct: number | null;
  net_pnl_usd: number;
  profit_factor: number | null;
  best_deal_usd: number | null;
  worst_deal_usd: number | null;
  by_symbol: { symbol: string; deals: number; net_pnl: number }[];
}

const btn =
  'inline-flex items-center gap-1.5 rounded-lg border border-line-2 bg-panel px-3 py-1.5 text-xs font-medium text-muted hover:text-fg';

/** Weekly scoreboard from real MT5 closed deals — the honest mirror. */
export default function WeeklyReviewCard() {
  const [data, setData] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await apiGet<Review>('/mt5/trade/review?days=7', { fresh: true }));
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, []);

  useEffect(() => {
    void load();
    const t = setInterval(() => void load(), 120_000);
    return () => clearInterval(t);
  }, [load]);

  return (
    <Card
      title="Weekly review — real closed deals"
      subtitle="From your MT5 deal history, not estimates. This is the scoreboard the discipline rules are judged on."
      action={
        <button onClick={() => void load()} className={btn}>
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      }
    >
      {!data ? (
        <p className="text-sm text-muted">{error ?? 'Loading deal history…'}</p>
      ) : data.closed_deals === 0 ? (
        <p className="text-sm text-muted">No closed deals in the last 7 days.</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
            <Stat label="Net P/L (7d)" value={money(data.net_pnl_usd, { sign: true })} tone={data.net_pnl_usd >= 0 ? 'up' : 'down'} />
            <Stat label="Closed deals" value={data.closed_deals} sub={`${data.wins}W · ${data.losses}L`} />
            <Stat label="Win rate" value={data.win_rate_pct != null ? pct(data.win_rate_pct / 100, 0) : '—'} />
            <Stat label="Profit factor" value={data.profit_factor != null ? num(data.profit_factor) : '—'} tone={(data.profit_factor ?? 0) >= 1 ? 'up' : 'down'} />
            <Stat label="Best / worst" value={`${money(data.best_deal_usd, { sign: true })} / ${money(data.worst_deal_usd, { sign: true })}`} />
          </div>
          <ul className="mt-3 space-y-1 text-xs">
            {data.by_symbol.map((g) => (
              <li key={g.symbol} className="flex items-center justify-between gap-2">
                <span className="num text-muted">{g.symbol} · {g.deals} deals</span>
                <span className={`num font-medium ${g.net_pnl >= 0 ? 'text-up' : 'text-down'}`}>{money(g.net_pnl, { sign: true })}</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 flex items-center gap-1.5 text-[11px] text-faint">
            <BarChart3 className="h-3.5 w-3.5" />
            Partial closes count as deals — a banked 50% win and its remainder are two rows here.
          </p>
        </>
      )}
    </Card>
  );
}

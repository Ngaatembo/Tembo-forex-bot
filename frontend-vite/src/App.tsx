import { useEffect, useState, type ComponentType } from 'react';
import { LayoutDashboard, Scale, CandlestickChart, Bot, FlaskConical, Newspaper, ShieldCheck, HeartHandshake, Terminal, Bell, BellRing } from 'lucide-react';
import { API_BASE_URL, apiGet, apiPost, onWakeChange, useApi } from './lib/api';
import type { Health } from './lib/types';
import { Dot } from './components/ui';
import Overview from './pages/Overview';
import Decisions from './pages/Decisions';
import Markets from './pages/Markets';
import BotBriefing from './pages/Bot';
import Research from './pages/Research';
import News from './pages/News';
import Companion from './pages/Companion';
import Mt5 from './pages/Mt5';

type RouteKey = 'overview' | 'decisions' | 'markets' | 'bot' | 'companion' | 'mt5' | 'research' | 'news';

const ROUTES: { key: RouteKey; label: string; short: string; icon: ComponentType<{ className?: string }>; page: ComponentType<{ go: (r: string) => void }> }[] = [
  { key: 'overview', label: 'Overview', short: 'Home', icon: LayoutDashboard, page: Overview },
  { key: 'decisions', label: 'Decisions', short: 'Decide', icon: Scale, page: Decisions },
  { key: 'markets', label: 'Markets', short: 'Markets', icon: CandlestickChart, page: Markets },
  { key: 'companion', label: 'Trade Companion', short: 'Companion', icon: HeartHandshake, page: Companion },
  { key: 'mt5', label: 'MT5 live', short: 'MT5', icon: Terminal, page: Mt5 },
  { key: 'bot', label: 'Bot briefing', short: 'Bot', icon: Bot, page: BotBriefing },
  { key: 'research', label: 'Research', short: 'Research', icon: FlaskConical, page: Research },
  { key: 'news', label: 'News & calendar', short: 'News', icon: Newspaper, page: News },
];

function parseHash(): { route: RouteKey } {
  const r = window.location.hash.replace(/^#\/?/, '').split('/')[0];
  return { route: (ROUTES.find((x) => x.key === r)?.key ?? 'overview') as RouteKey };
}

function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <div className="grid h-8 w-8 place-items-center rounded-lg border border-gold/30 bg-gold-soft">
        <svg viewBox="0 0 32 32" className="h-5 w-5">
          <path d="M5 22l7-8 5 4 10-11" fill="none" stroke="#e5b64a" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
      <div className="leading-tight">
        <div className="text-sm font-semibold tracking-tight">Tembo</div>
        <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-faint">Forex bot</div>
      </div>
    </div>
  );
}

function StatusChip({ health, loading, waking }: { health: Health | null; loading: boolean; waking: boolean }) {
  let tone: 'good' | 'warn' | 'bad' | 'muted' = 'muted';
  let text = 'Connecting…';
  if (waking) {
    tone = 'warn';
    text = 'Waking server…';
  } else if (health) {
    tone = health.status === 'ok' ? 'good' : 'warn';
    text = health.status === 'ok' ? 'Backend online' : 'Backend online · degraded';
  } else if (!loading) {
    tone = 'bad';
    text = 'Backend offline';
  }
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-line bg-panel px-2.5 py-1 text-[11px] font-medium text-muted">
      <Dot tone={tone} pulse={waking || (loading && !health)} />
      {text}
    </span>
  );
}

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const raw = atob(base64);
  const arr = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) arr[i] = raw.charCodeAt(i);
  return arr;
}

function NotifyButton() {
  const [subscribed, setSubscribed] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!('serviceWorker' in navigator) || !('PushManager' in window)) return;
    navigator.serviceWorker.getRegistration().then((reg) =>
      reg?.pushManager.getSubscription().then((sub) => setSubscribed(!!sub)).catch(() => undefined),
    ).catch(() => undefined);
  }, []);
  async function toggle() {
    setBusy(true);
    try {
      if (subscribed) {
        const reg = await navigator.serviceWorker.getRegistration();
        const sub = await reg?.pushManager.getSubscription();
        if (sub) {
          await apiPost('/alerts/unsubscribe', { endpoint: sub.endpoint }).catch(() => undefined);
          await sub.unsubscribe();
        }
        setSubscribed(false);
        return;
      }
      const perm = await Notification.requestPermission();
      if (perm !== 'granted') throw new Error('Notifications were not allowed by the browser.');
      const reg = await navigator.serviceWorker.register('/sw.js');
      const { public_key } = await apiGet<{ public_key: string }>('/alerts/public-key');
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(public_key) as BufferSource,
      });
      await apiPost('/alerts/subscribe', sub.toJSON());
      setSubscribed(true);
      const test = await apiPost<{ status: string }>('/alerts/test', { endpoint: sub.endpoint }).catch(() => null);
      window.alert(test ? 'Notifications ON — test sent. You will get signal + companion alerts even with Tembo closed.' : 'Notifications ON — watch for the next signal/companion alert.');
    } catch (e) {
      window.alert(`Could not turn on notifications: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  }
  return (
    <button
      onClick={() => void toggle()}
      disabled={busy}
      title={subscribed ? 'Trading notifications ON — tap to turn off' : 'Turn on trading signal notifications'}
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium disabled:opacity-50 ${
        subscribed ? 'border-up/40 bg-up-soft text-up' : 'border-line bg-panel text-muted hover:text-fg'
      }`}
    >
      {subscribed ? <BellRing className="h-3.5 w-3.5" /> : <Bell className="h-3.5 w-3.5" />}
      <span className="hidden sm:inline">{subscribed ? 'Alerts on' : 'Alerts off'}</span>
    </button>
  );
}

export default function App() {
  const [{ route }, setLoc] = useState(parseHash());
  const [waking, setWaking] = useState(false);
  const health = useApi<Health>('/health');

  useEffect(() => {
    const h = () => {
      setLoc(parseHash());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener('hashchange', h);
    return () => window.removeEventListener('hashchange', h);
  }, []);
  useEffect(() => onWakeChange(setWaking), []);

  const go = (r: string) => {
    window.location.hash = `/${r}`;
  };
  const current = ROUTES.find((r) => r.key === route)!;
  const Page = current.page;

  return (
    <div className="min-h-screen lg:flex">
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-ink px-4 py-5 lg:flex">
        <Logo />
        <nav className="mt-8 space-y-1">
          {ROUTES.map((r) => {
            const active = r.key === route;
            return (
              <a
                key={r.key}
                href={`#/${r.key}`}
                className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  active ? 'bg-panel-2 text-fg' : 'text-muted hover:bg-panel hover:text-fg'
                }`}
              >
                <r.icon className={`h-4 w-4 ${active ? 'text-gold' : ''}`} />
                {r.label}
              </a>
            );
          })}
        </nav>
        <div className="mt-auto space-y-3">
          <div className="rounded-xl border border-line bg-panel p-3 text-xs text-muted">
            <div className="flex items-center gap-2 font-medium text-fg">
              <ShieldCheck className="h-4 w-4 text-up" /> Live data · advisory only
            </div>
            <p className="mt-1 leading-relaxed">
              Real Deriv + MT5 prices and your real MT5 account. Tembo never places orders — guidance only, you execute in MT5.
            </p>
          </div>
          <div className="truncate text-[10px] text-faint" title={API_BASE_URL}>
            API: {API_BASE_URL.replace(/^https?:\/\//, '')}
          </div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        {/* Top bar */}
        <header className="sticky top-0 z-20 border-b border-line bg-ink/85 backdrop-blur">
          <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
            <div className="lg:hidden">
              <Logo />
            </div>
            <div className="hidden text-sm font-medium text-muted lg:block">{current.label}</div>
            <NotifyButton />
            <StatusChip health={health.data} loading={health.loading} waking={waking} />
          </div>
          {waking && (
            <div className="border-t border-warn/20 bg-warn-soft/70 px-4 py-1.5 text-center text-[11px] text-warn">
              Tembo is starting up on this PC (Docker). It usually takes a few seconds, and the data will load by itself.
            </div>
          )}
        </header>

        <main className="mx-auto max-w-6xl px-4 pb-28 pt-5 sm:px-6 lg:pb-12">
          <Page go={go} />
        </main>
      </div>

      {/* Mobile bottom nav */}
      <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-ink/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden">
        <div className="mx-auto grid max-w-lg grid-cols-8">
          {ROUTES.map((r) => {
            const active = r.key === route;
            return (
              <a key={r.key} href={`#/${r.key}`} className={`flex flex-col items-center gap-1 py-2.5 text-[10px] font-medium ${active ? 'text-gold' : 'text-faint'}`}>
                <r.icon className="h-5 w-5" />
                {r.short}
              </a>
            );
          })}
        </div>
      </nav>
    </div>
  );
}

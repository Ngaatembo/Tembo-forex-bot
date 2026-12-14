import { useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useApi } from '../lib/api';
import type { Baseline, ResearchCandidate, ResearchFamily, ResearchOverview, ValidatedConfig } from '../lib/types';
import { INSTRUMENTS, STATUS_TEXT, compactMoney, humanize, money, num, pct, shortDate } from '../lib/format';
import { Card, ErrorBlock, KV, LoadingBlock, Notice, PageHeader, Pill, Segmented, Stat } from '../components/ui';
import snapshot from '../data/researchSnapshot.json';
import Experiment3B from '../components/Experiment3B';

type Inst = (typeof INSTRUMENTS)[number];

function WindowChart({ instrument }: { instrument: Inst }) {
  const s = snapshot.selector.find((x) => x.instrument === instrument)!;
  const data = s.per_window.map((w, i) => ({
    name: `W${i + 1}`,
    range: `${shortDate(w.oos_start)} – ${shortDate(w.oos_end)}`,
    pnl: w.net_pnl ?? 0,
    traded: w.net_pnl != null,
    status: w.status,
    selected: w.selected,
  }));
  return (
    <div className="h-56 w-full" role="img" aria-label={`Out-of-sample result per test window for ${instrument}`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#222a36" vertical={false} />
          <XAxis dataKey="name" tick={{ fill: '#5d6776', fontSize: 10 }} axisLine={false} tickLine={false} />
          <YAxis tickFormatter={(v: number) => `$${Math.round(v / 100) / 10}k`} tick={{ fill: '#5d6776', fontSize: 10, fontFamily: 'JetBrains Mono' }} axisLine={false} tickLine={false} width={44} />
          <ReferenceLine y={0} stroke="#2c3544" />
          <Tooltip
            cursor={{ fill: 'rgba(255,255,255,0.03)' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as (typeof data)[number];
              return (
                <div className="max-w-[240px] rounded-xl border border-line-2 bg-panel-2 px-3 py-2 text-xs shadow-xl">
                  <div className="text-muted">{d.range}</div>
                  {d.traded ? (
                    <>
                      <div className={`num mt-1 text-sm font-semibold ${d.pnl >= 0 ? 'text-up' : 'text-down'}`}>{money(d.pnl, { sign: true })}</div>
                      <div className="num mt-0.5 truncate text-faint">{d.selected}</div>
                    </>
                  ) : (
                    <div className="mt-1 font-medium text-fg">Stood aside: {STATUS_TEXT[d.status] ?? humanize(d.status)}</div>
                  )}
                </div>
              );
            }}
          />
          <Bar dataKey="pnl" radius={[4, 4, 0, 0]} maxBarSize={28}>
            {data.map((d) => (
              <Cell key={d.name} fill={!d.traded ? '#2c3544' : d.pnl >= 0 ? '#3ecf8e' : '#f06a6a'} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function pfTone(pf: number) {
  return pf >= 1.1 ? 'text-up' : pf >= 1 ? 'text-warn' : 'text-down';
}

function paramsText(params: Record<string, unknown>) {
  const entries = Object.entries(params ?? {});
  if (!entries.length) return '—';
  return entries.map(([k, v]) => `${k}=${String(v)}`).join(' · ');
}

function configDetail(c: ValidatedConfig) {
  const regimes = Object.entries(c.regime_evidence ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 4)
    .map(([k, v]) => `${humanize(k)} (${v})`)
    .join(' · ');
  return (
    <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line pt-3 text-sm sm:grid-cols-4">
      <KV k="Config" v={<span className="num break-all">{c.config_id}</span>} />
      <KV k="Parameters" v={paramsText(c.parameters)} />
      <KV k="Exit" v={paramsText(c.exit_config_summary)} />
      <KV k="Costs" v={paramsText(c.cost_assumptions)} />
      <KV k="Evidence" v={`${shortDate(c.evidence_period_start)} – ${shortDate(c.evidence_period_end)}`} />
      <KV k="Gate / verdict" v={`${humanize(c.gate_status)} / ${humanize(c.verdict)}`} />
      <KV k="Statistical level" v={humanize(c.statistical_level)} />
      <KV k="Regime evidence" v={regimes || '—'} />
    </div>
  );
}

export default function Research() {
  const [inst, setInst] = useState<Inst>('XAU/USD');
  const [gateFilter, setGateFilter] = useState<string>('All');
  const [selectedConfig, setSelectedConfig] = useState<string | null>(null);
  const [showAllTrials, setShowAllTrials] = useState(false);
  const ov = useApi<ResearchOverview>('/research/overview');
  const cands = useApi<ResearchCandidate[]>('/research/candidates');
  const fams = useApi<ResearchFamily[]>('/research/families');
  const base = useApi<Baseline>('/research/baseline');

  const sel = snapshot.selector.find((x) => x.instrument === inst)!;
  const fixed = snapshot.fixed_strategies.filter((f) => f.instrument === inst);
  const allCands = cands.data ?? [];

  const configs = useMemo(() => {
    const all = ov.data?.configs ?? [];
    return gateFilter === 'All' ? all : all.filter((c) => c.gate_status === gateFilter);
  }, [ov.data, gateFilter]);

  const selectedDetail = useMemo(
    () => (ov.data?.configs ?? []).find((c) => c.config_id === selectedConfig) ?? null,
    [ov.data, selectedConfig],
  );

  const trials = ov.data?.registry.trials ?? [];
  const shownTrials = showAllTrials ? trials.slice(0, 40) : trials.slice(0, 10);

  return (
    <div>
      <PageHeader title="Research">
        Every strategy must prove itself on data it has never seen before Tembo will signal it live.
        Live evidence is at the top — straight from the backend registries. Dated snapshots are kept
        below as archive, clearly labelled, so nothing here is silently stale.
      </PageHeader>

      {/* ---------- LIVE EVIDENCE ---------- */}
      {ov.loading && !ov.data ? (
        <Card title="Live evidence" subtitle="Loading registries from the backend…">
          <LoadingBlock rows={5} />
        </Card>
      ) : ov.error && !ov.data ? (
        <Card title="Live evidence">
          <ErrorBlock error={ov.error} onRetry={ov.reload} />
        </Card>
      ) : ov.data ? (
        <>
          <Card
            title="Live evidence — right now"
            subtitle={`Read-only · generated ${new Date(ov.data.generated_at).toLocaleString()} · real-money execution ${ov.data.mode.live_execution_enabled ? 'ON' : 'off'} · demo-confirm ${ov.data.mode.demo_execution_enabled ? 'on' : 'off'}`}
          >
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
              <Stat label="Registered trials" value={ov.data.totals.registered_trials} sub="every variant ever evaluated" />
              <Stat label="Validated configs" value={ov.data.totals.validated_configs} sub={`${ov.data.totals.promising_configs} promising`} tone="gold" />
              <Stat label="Paper candidates" value={ov.data.totals.paper_candidate_configs} sub="ready for paper review" />
              <Stat label="Rejected / closed" value={ov.data.totals.rejected_configs} sub="kept as evidence" tone="down" />
              <Stat label="Wave 4 passed" value={`${ov.data.totals.wave4_passed}/${ov.data.totals.wave4_trials}`} sub="46 clean-room trials" tone="down" />
            </div>
            <p className="mt-3 text-xs leading-relaxed text-muted">{ov.data.methodology}</p>
          </Card>

          <Card title="What the selector allows today" subtitle="The same gate the bot uses — per instrument, H1. PROMISING means keep studying; only TRADEABLE would be a validated edge." className="mt-4">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {ov.data.live_selection.map((row) => (
                <div key={row.instrument} className="rounded-xl border border-line bg-app/40 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-semibold">{row.instrument}</span>
                    <Pill status={row.status}>{humanize(row.status)}</Pill>
                  </div>
                  {row.selected_config ? (
                    <p className="num mt-1.5 break-all text-xs text-muted">
                      {row.selected_config.config_id} · {humanize(row.selected_config.strategy_family)} ·{' '}
                      {paramsText(row.selected_config.parameters)} · stats {humanize(row.selected_config.statistical_level)}
                    </p>
                  ) : (
                    <p className="mt-1.5 text-xs leading-relaxed text-muted">{row.reason}</p>
                  )}
                  {row.research_recommendation && (
                    <p className="mt-1 text-xs leading-relaxed text-faint">{row.research_recommendation}</p>
                  )}
                  <p className="mt-1.5 text-[11px] text-faint">
                    Considered: {row.considered.length ? row.considered.map((c) => `${c.config_id} (${humanize(c.gate_status)})`).join(' · ') : 'none on record'}
                  </p>
                </div>
              ))}
            </div>
          </Card>

          <Card
            title="Validated strategy configs"
            subtitle={`${configs.length} shown · click a row for exit rules, costs and regime evidence`}
            pad={false}
            className="mt-4"
          >
            <div className="px-4 pt-3 sm:px-5">
              <Segmented options={['All', 'PROMISING', 'CLOSED', 'REJECT_EARLY']} value={gateFilter} onChange={setGateFilter} />
            </div>
            <div className="overflow-x-auto">
              <table className="mt-2 w-full text-xs">
                <thead>
                  <tr className="text-left text-[10px] uppercase tracking-wider text-faint">
                    <th className="px-4 py-2 font-medium sm:px-5">Config</th>
                    <th className="hidden px-2 py-2 font-medium md:table-cell">Instrument</th>
                    <th className="hidden px-2 py-2 font-medium lg:table-cell">Family</th>
                    <th className="hidden px-2 py-2 font-medium lg:table-cell">Params</th>
                    <th className="px-2 py-2 text-right font-medium">Gate</th>
                    <th className="hidden px-2 py-2 font-medium sm:table-cell">Verdict</th>
                    <th className="hidden px-4 py-2 text-right font-medium sm:table-cell sm:px-5">Evidence</th>
                  </tr>
                </thead>
                <tbody className="num">
                  {configs.map((c) => (
                    <tr
                      key={c.config_id}
                      onClick={() => setSelectedConfig(selectedConfig === c.config_id ? null : c.config_id)}
                      className={`cursor-pointer border-t border-line hover:bg-panel-2 ${selectedConfig === c.config_id ? 'bg-panel-2' : ''}`}
                    >
                      <td className="max-w-[280px] truncate px-4 py-2.5 font-sans font-medium sm:px-5" title={c.config_id}>{c.config_id}</td>
                      <td className="hidden px-2 py-2.5 md:table-cell">{c.instrument} {c.timeframe}</td>
                      <td className="hidden px-2 py-2.5 lg:table-cell">{humanize(c.strategy_family)}</td>
                      <td className="hidden px-2 py-2.5 text-muted lg:table-cell">{paramsText(c.parameters)}</td>
                      <td className="px-2 py-2.5 text-right"><Pill status={c.gate_status}>{humanize(c.gate_status)}</Pill></td>
                      <td className="hidden px-2 py-2.5 text-muted sm:table-cell">{humanize(c.verdict)}</td>
                      <td className="hidden px-4 py-2.5 text-right text-muted sm:table-cell sm:px-5">{shortDate(c.evidence_period_start)}–{shortDate(c.evidence_period_end)}</td>
                    </tr>
                  ))}
                  {!configs.length && (
                    <tr><td colSpan={7} className="px-4 py-6 text-center text-muted">No configs with gate “{humanize(gateFilter)}”.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            {selectedDetail && <div className="px-4 pb-4 sm:px-5">{configDetail(selectedDetail)}</div>}
          </Card>

          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="Trial registry — every variant ever tested" subtitle={`${ov.data.registry.total_trials} trials counted. Failures stay in the count so winners cannot be cherry-picked.`}>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(ov.data.registry.verdict_counts).map(([v, n]) => (
                  <Pill key={v} status={v === 'UNRECORDED' ? null : v} tone={v === 'PROMISING' ? 'warn' : v === 'UNRECORDED' ? 'muted' : 'bad'}>
                    {humanize(v)} · {n}
                  </Pill>
                ))}
              </div>
              <div className="mt-3 space-y-1.5">
                {ov.data.registry.by_experiment.slice(0, 8).map((g) => (
                  <div key={g.name} className="flex items-center justify-between gap-2 text-xs">
                    <span className="num truncate text-muted" title={g.name}>{g.name}</span>
                    <span className="num shrink-0">
                      {g.trial_count} trials · {g.failed_count} failed{g.pending_count ? ` · ${g.pending_count} unrecorded` : ''}
                    </span>
                  </div>
                ))}
              </div>
              <div className="mt-4 border-t border-line pt-3">
                <p className="text-xs font-medium text-muted">Most recent trials</p>
                <ul className="mt-2 space-y-1.5 text-xs">
                  {shownTrials.map((t, i) => (
                    <li key={`${t.trial_id ?? t.experiment}-${i}`} className="flex flex-wrap items-center gap-2">
                      <Pill tone={t.verdict === 'PROMISING' ? 'warn' : t.verdict ? 'bad' : 'muted'}>
                        {t.verdict ? humanize(t.verdict) : 'Unrecorded'}
                      </Pill>
                      <span className="num text-fg">{humanize(t.family ?? '—')} · {t.instrument ?? '—'}</span>
                      {t.metrics.profit_factor != null && (
                        <span className={`num ${pfTone(t.metrics.profit_factor)}`}>PF {num(t.metrics.profit_factor)}</span>
                      )}
                      {t.deflated_sharpe != null && <span className="num text-faint">DSR {num(t.deflated_sharpe, 2)}</span>}
                      <span className="num text-faint">{t.experiment}</span>
                    </li>
                  ))}
                </ul>
                {trials.length > 10 && (
                  <button
                    onClick={() => setShowAllTrials(!showAllTrials)}
                    className="mt-2 text-xs font-medium text-gold hover:underline"
                  >
                    {showAllTrials ? 'Show fewer trials' : `Show ${Math.min(40, trials.length) - 10} more trials`}
                  </button>
                )}
              </div>
            </Card>

            <Card title="Wave 4 — 46 pre-registered trials, 0 passed" subtitle={ov.data.wave4.generated_at ? `Run ${shortDate(ov.data.wave4.generated_at)} · clean-room, real costs, CPCV + deflated Sharpe gates` : 'Clean-room trials'}>
              {(ov.data.wave4.families ?? []).map((f) => (
                <div key={f.family} className="flex items-start justify-between gap-3 border-b border-line py-2.5 last:border-0">
                  <div>
                    <div className="text-sm font-medium">{humanize(f.family)}</div>
                    <div className="num mt-0.5 text-[11px] text-faint">
                      {f.trials} trials · best PF {f.best_profit_factor ?? '—'} · best DSR {f.best_deflated_sharpe ?? '—'} · best mean R {f.best_mean_r ?? '—'}
                    </div>
                  </div>
                  <Pill tone="bad">{f.passed}/{f.trials} passed</Pill>
                </div>
              ))}
              {ov.data.wave4.gates && (
                <div className="mt-3 grid grid-cols-1 gap-1 text-xs text-muted sm:grid-cols-2">
                  {Object.entries(ov.data.wave4.gates).map(([k, v]) => (
                    <KV key={k} k={humanize(k)} v={<span className="num">{v}</span>} />
                  ))}
                </div>
              )}
              {ov.data.wave4.note && <p className="mt-3 text-[11px] leading-relaxed text-faint">{ov.data.wave4.note}</p>}
              <Notice tone="muted">
                A Wave 4 pass would only have authorised more research — never live trading. The best SuperTrend
                variant reached profit factor 1.19 with deflated Sharpe 0.05: interesting, not evidence.
              </Notice>
            </Card>
          </div>

          {ov.data.cleanroom_retest?.instruments && (
            <Card
              title="Clean-room logic retest — the bot's signal families"
              subtitle="Public preset logic re-implemented from descriptions (no Apex code), BASE costs, CPCV folds. This is where today's Bot signals come from."
              className="mt-4"
            >
              <div className="space-y-3">
                {Object.entries(ov.data.cleanroom_retest.instruments).map(([inst, strategies]) =>
                  Object.entries(strategies)
                    .filter(([, s]) => s && typeof s === 'object' && 'trades' in s)
                    .map(([name, s]) => (
                      <div key={`${inst}-${name}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line pb-2 text-xs last:border-0">
                        <span className="font-medium text-fg">{inst} · {humanize(name)}</span>
                        <span className="num text-muted">{s.trades} trades</span>
                        <span className="num text-muted">win {num(s.win_rate_pct, 1)}%</span>
                        <span className={`num font-medium ${pfTone(s.profit_factor_r ?? 0)}`}>PF(R) {num(s.profit_factor_r)}</span>
                        <span className="num text-muted">ΣR {num(s.sum_r, 1)}</span>
                        <span className="num text-muted">CPCV folds positive {num((s.cpcv_positive_fold_fraction ?? 0) * 100, 0)}%</span>
                        {ov.data?.cleanroom_retest?.dsr?.[`${inst}:${name}`] && (
                          <span className="num text-faint">
                            DSR {num(ov.data?.cleanroom_retest?.dsr?.[`${inst}:${name}`]?.registry_n, 2)}
                          </span>
                        )}
                      </div>
                    )),
                )}
              </div>
              {ov.data.cleanroom_retest.note && (
                <p className="mt-3 text-[11px] leading-relaxed text-faint">{ov.data.cleanroom_retest.note}</p>
              )}
              <Notice tone="warn">
                Strongest lead in the building: Donchian on gold and the session strategies on USD/JPY. Still demo
                evidence — the forward test (Bot page) is what turns this into proof.
              </Notice>
            </Card>
          )}
        </>
      ) : null}

      {/* ---------- CANDIDATES / BASELINE / FAMILIES (live) ---------- */}
      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card title="Strategy candidates" subtitle="Live from the backend research registry — all of them, failures included" pad={false} className="lg:col-span-2">
          {cands.loading && !cands.data ? (
            <div className="p-4"><LoadingBlock rows={5} /></div>
          ) : cands.error && !cands.data ? (
            <div className="p-4"><ErrorBlock error={cands.error} onRetry={cands.reload} /></div>
          ) : (
            <ul className="divide-y divide-line">
              {allCands.map((c) => (
                <li key={c.candidate_id} className="px-4 py-3 sm:px-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="text-sm font-medium">{c.name}</div>
                      <p className="mt-0.5 text-xs leading-relaxed text-muted">{c.description}</p>
                    </div>
                    <Pill status={c.verdict}>{humanize(c.verdict)}</Pill>
                  </div>
                  <div className="mt-1.5 text-[11px] text-faint">
                    {humanize(c.family)} · {c.experiment_ids.length} experiment{c.experiment_ids.length === 1 ? '' : 's'} · gate {humanize(c.gate_status).toLowerCase()}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="min-w-0 space-y-4">
          <Card title="Original baseline" subtitle="SMA 10/50 crossover, EUR/USD, 2012–2022">
            {base.loading && !base.data ? (
              <LoadingBlock rows={4} />
            ) : base.error && !base.data ? (
              <ErrorBlock error={base.error} onRetry={base.reload} />
            ) : base.data ? (
              <>
                <KV k="Trades" v={<span className="num">{base.data.historical_reference.trade_count.toLocaleString()}</span>} />
                <KV k="Profit factor (no costs)" v={<span className="num text-down">{num(base.data.historical_reference.zero_cost_profit_factor)}</span>} />
                <KV k="Return with costs" v={<span className="num text-down">{pct(base.data.historical_reference.base_cost_return, 0)}</span>} />
                <KV k="Max drawdown" v={<span className="num text-down">{pct(base.data.historical_reference.max_drawdown_percent, 0)}</span>} />
                <p className="mt-2 text-xs text-muted">The starting strategy lost money even with zero costs. Everything else is measured against it.</p>
              </>
            ) : null}
          </Card>

          <Card title="Strategy families" subtitle="How much each idea has been tested">
            {fams.loading && !fams.data ? (
              <LoadingBlock rows={4} />
            ) : fams.error && !fams.data ? (
              <ErrorBlock error={fams.error} onRetry={fams.reload} />
            ) : (
              <ul className="space-y-3">
                {(fams.data ?? []).map((f) => (
                  <li key={f.family} className="flex items-center justify-between gap-2">
                    <div>
                      <div className="text-sm font-medium">{humanize(f.family)}</div>
                      <div className="text-[11px] text-faint">
                        {f.experiment_count} experiments · {f.rejected_count + f.oos_failure_count} failed
                      </div>
                    </div>
                    <Pill status={f.saturation_status === 'SATURATED' ? 'MEDIUM' : 'ACTIVE'}>{humanize(f.saturation_status)}</Pill>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>

      {/* ---------- ARCHIVE (dated snapshot, not live) ---------- */}
      <div className="mt-6 flex items-center gap-3">
        <h2 className="text-sm font-semibold">Archive — September 2026 snapshot</h2>
        <Pill tone="muted">Not live data</Pill>
      </div>
      <p className="mt-1 text-xs text-muted">
        Frozen results from Edge Validation Experiments 1–3. Kept for the record; the selector above is the live truth.
      </p>

      <div className="mt-3">
        <Experiment3B />
      </div>

      <Card
        title="Walk-forward validation (archive)"
        subtitle={`${snapshot.data_period}. Each window: ${snapshot.walk_forward.development_days}d build, ${snapshot.walk_forward.validation_days}d check, ${snapshot.walk_forward.out_of_sample_days}d unseen test.`}
        className="mt-4"
      >
        <Segmented options={INSTRUMENTS} value={inst} onChange={setInst} />
        <div className="mt-4 grid grid-cols-3 gap-4">
          <Stat label="Windows traded" value={`${sel.windows_traded}/${sel.windows}`} />
          <Stat label="Profitable" value={sel.windows_traded ? `${sel.windows_positive}/${sel.windows_traded}` : '—'} tone={sel.windows_traded && sel.windows_positive === sel.windows_traded ? 'up' : undefined} />
          <Stat label="Unseen-data P&L" value={sel.windows_traded ? compactMoney(sel.total_oos_net_pnl) : '$0'} sub="$10k per window" tone={sel.total_oos_net_pnl > 0 ? 'up' : undefined} />
        </div>
        <div className="mt-4">
          <WindowChart instrument={inst} />
        </div>
        <div className="mt-2 flex flex-wrap gap-4 text-[11px] text-muted">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-up" /> Profitable window
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-down" /> Losing window
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-line-2" /> Stood aside (no trusted strategy)
          </span>
        </div>
        <div className="mt-4">
          <Notice tone={inst === 'XAU/USD' ? 'warn' : 'muted'}>
            {inst === 'XAU/USD'
              ? 'Gold was the only lead here: the selector traded 9 of 11 windows and all 9 made money. These runs used near-zero gold costs; see Experiment 3B above for real costs and 2024–26 data.'
              : inst === 'EUR/USD'
                ? 'No strategy survived for EUR/USD. The selector correctly refused to trade in every window.'
                : 'GBP/USD had occasional promising windows but not enough evidence to trade.'}
          </Notice>
        </div>
        <p className="mt-3 text-[11px] text-faint">
          Snapshot of Edge Validation Experiments 1 and 2 ({shortDate(snapshot.snapshot_date)}). Past out-of-sample results do not guarantee future profit.
        </p>
      </Card>

      <Card title={`Fixed strategies on ${inst} (archive)`} subtitle="Same strategy every window, no selection. Profit factor above 1.0 means it made money after costs." pad={false} className="mt-4">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-[10px] uppercase tracking-wider text-faint">
                <th className="px-4 py-2 font-medium sm:px-5">Strategy</th>
                <th className="hidden px-2 py-2 text-right font-medium sm:table-cell">Trades</th>
                <th className="px-2 py-2 text-right font-medium">Win rate</th>
                <th className="px-4 py-2 text-right font-medium sm:px-2">Profit factor</th>
                <th className="hidden px-4 py-2 text-right font-medium sm:table-cell sm:px-5">Windows up</th>
              </tr>
            </thead>
            <tbody className="num whitespace-nowrap">
              {fixed.map((f) => (
                <tr key={f.strategy} className="border-t border-line">
                  <td className="whitespace-normal px-4 py-2.5 font-sans font-medium sm:px-5">{f.strategy}</td>
                  <td className="hidden px-2 py-2.5 text-right sm:table-cell">{f.oos_trades.toLocaleString()}</td>
                  <td className="px-2 py-2.5 text-right">{pct(f.win_rate, 0)}</td>
                  <td className={`px-4 py-2.5 text-right font-medium sm:px-2 ${pfTone(f.profit_factor)}`}>{num(f.profit_factor)}</td>
                  <td className="hidden px-4 py-2.5 text-right sm:table-cell sm:px-5">{f.windows_profitable_pct.toFixed(0)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

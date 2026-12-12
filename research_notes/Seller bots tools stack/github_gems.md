# Open-Source GitHub Gems for Tembo (verified Dec 2026)

## 1. Overall ranking: install-now / try-later / avoid

### Takeaway
Install only four things now — QuantStats, ML4T Diagnostic, dukascopy-node, pandas-ta-classic — plus two companion reference installs (LuxAlgo trade-journal, EarnForex PositionSizer in MT5 demo). Everything else is an isolated experiment or dead/licence-trapped. No candidate found provides cost-adjusted forex edge evidence that would change Tembo's Step 1–3 `NO_VALIDATED_EDGE` results.

| Verdict | Tools |
|---|---|
| **Install-now** | QuantStats, ml4t/diagnostic, dukascopy-node, pandas-ta-classic, LuxAlgo/trade-journal (Docker pilot), EarnForex/PositionSizer (MT5 demo only) |
| **Try-later (isolated venv/experiment)** | tradedesk-marketdata, skfolio, Riskfolio-Lib, pmorissette/bt, stockstats (parity oracle), ruptures, tsfresh (small subset), abhidp/TV2MT5 (design reference), kasperSkytte/tradezulu (watch), cloudQuant/fincore (watch only) |
| **Avoid** | quantopian/pyfolio (dead), mhallsmoore/qstrader (dead since 2024), fmilthaler/FinQuant (dead since 2023), mementum/backtrader (GPL-3, stale), alteryx/featuretools (archived), stefan-jansen/pyfolio-reloaded + empyrical-reloaded for *new* builds (minimal maintenance), Eleven-Trading/TradeNote (GPL-3 + stale), dj1p/tradingview-mt5-webhook (no licence, 1 star), allanninal/risk-position-tool (PolyForm Noncommercial), TradingAgents & FinRL-X as signal evidence (see §7) |

### Cited Findings
- QuantStats: 8,012 stars, pushed 2026-11-02, Apache-2.0 — [ranaroussi/quantstats](https://github.com/ranaroussi/quantstats)
- ML4T Diagnostic: 60 stars, MIT, created 2026-01-20, v0.2.1 released 13 Nov, Python 3.12–3.14, Windows supported — [ml4t/diagnostic](https://github.com/ml4t/diagnostic); [ml4t-diagnostic on PyPI](https://pypi.org/project/ml4t-diagnostic/)
- dukascopy-node: 1,026 stars, pushed 2026-12-02, v1.52.0 (2026-12-02 changelog), MIT per package.json, Node ≥20 — [Leo4815162342/dukascopy-node](https://github.com/Leo4815162342/dukascopy-node); [CHANGELOG](https://github.com/Leo4815162342/dukascopy-node/blob/master/CHANGELOG.md)
- pandas-ta-classic: 498 stars, pushed 2026-12-12, MIT, community fork after original pandas-ta repo disappeared — [xgboosted/pandas-ta-classic](https://github.com/xgboosted/pandas-ta-classic); original 404 verified via GitHub API `twopirllc/pandas-ta | ERROR HTTP Error 404`
- LuxAlgo trade-journal: 682 stars, pushed 2026-11-30, MIT, self-hosted, broker sync + MT5 report — [LuxAlgo/trade-journal](https://github.com/LuxAlgo/trade-journal)
- EarnForex PositionSizer: 623 stars, commits 2026-12-12, Apache-2.0, MT4/MT5 EA position sizing — [EarnForex/PositionSizer](https://github.com/EarnForex/PositionSizer); [commits](https://github.com/EarnForex/PositionSizer/commits/master/)

### Inferences
- Tembo's bottleneck is not another backtester — it is validated data beyond 2y Yahoo H1, independent validation-math cross-checks, and companion/journal UX. The install-now list maps 1:1 to those gaps; portfolio optimisers and alternative backtesters only add value once a multi-symbol/multi-trial book exists.
- Stars are a weak signal here: the two highest-star finds (TradingAgents 126k, backtrader 24k) are explicitly *avoid* (no cost model / GPL+stale), while the most Tembo-relevant validation library has 60 stars.

### Gaps
- GitHub API unauthenticated rate limit (60/hr) was exhausted mid-research; last-push dates for repos checked after that point come from GitHub commits pages / release pages instead of the API, and are marked as such below.
- No candidate was actually installed or run in this research pass — every "experiment" below is a proposed, falsifiable test, not a result.

## 2. Reporting / analytics: QuantStats, pyfolio-reloaded, empyrical, ML4T Diagnostic

### Takeaway
Use QuantStats for tearsheets and ML4T Diagnostic as an independent audit of Tembo's purged-CPCV/DSR/PBO maths. Do not build new work on pyfolio-reloaded/empyrical-reloaded — both maintainers now point new projects to ML4T Diagnostic and describe their own repos as minimal maintenance.

### Cited Findings
- QuantStats is "Portfolio analytics for quants" under Apache-2.0, pushed 2026-11-02 — [ranaroussi/quantstats](https://github.com/ranaroussi/quantstats)
- Original Quantopian pyfolio: 6,446 stars but last push 2023-12-23 — dead for new purposes — [quantopian/pyfolio](https://github.com/quantopian/pyfolio)
- pyfolio-reloaded: 631 stars, pushed 2026-12-07, Apache-2.0, but README states "Pyfolio Reloaded is in minimal maintenance… All new feature development focuses on… ML4T Diagnostic" — [stefan-jansen/pyfolio-reloaded](https://github.com/stefan-jansen/pyfolio-reloaded)
- empyrical-reloaded: 137 stars, pushed 2026-12-12, Apache-2.0, same minimal-maintenance redirection to Diagnostic, with an explicit warning that similarly named metrics "need not have equivalent behavior" across annualization/missing-value conventions — [stefan-jansen/empyrical-reloaded](https://github.com/stefan-jansen/empyrical-reloaded)
- ML4T Diagnostic provides purged/combinatorial CV, Deflated Sharpe Ratio, PBO, White's Reality Check, FDR control, signal IC (HAC-adjusted), feature diagnostics and HTML tearsheets; MIT; Python 3.12–3.14 on Linux/macOS/Windows — [ml4t/diagnostic PyPI](https://pypi.org/project/ml4t-diagnostic/); [docs](https://www.ml4trading.io/docs/diagnostic/)
- A self-described empyrical/pyfolio successor, cloudQuant/fincore, exists but has only 10 stars (pushed 2026-12-06, MIT) — too new/unverified to adopt — [cloudQuant/fincore](https://github.com/cloudQuant/fincore/)

### Inferences
- **Install-now: QuantStats** (Apache-2.0, pure pip, Windows-native). Tembo use-case: auto-generate a tearsheet per trial-registry entry (paper + research runs) so NO_VALIDATED_EDGE verdicts ship with drawdown/return-distribution evidence. Experiment: feed Step 3 LightGBM out-of-fold returns; pass if QuantStats Sharpe/Sortino/max-DD match Tembo's own metrics within rounding, and the HTML report renders from the registry row alone.
- **Install-now: ml4t-diagnostic** as a *shadow validator*. Tembo use-case: independent re-computation of DSR/PBO on the exact Step 1–3 trial sets. Experiment: run Diagnostic's `ValidatedCrossValidation` + DSR/PBO on the registered SMA and LightGBM trials; pass/fail criterion is agreement (or a documented convention difference, e.g. annualisation) with Tembo's Step 1–3 numbers — disagreement triggers a maths audit, not a strategy change. Licence MIT removes the trap risk; CPU cost is small (returns-series maths, no model training).
- **Avoid for new builds:** pyfolio-reloaded/empyrical-reloaded (maintainer-redirected), quantopian/pyfolio (dead). Keep empyrical-reloaded only if an existing environment already depends on it.

### Gaps
- Diagnostic at 60 stars / v0.2.1 is young; no independent third-party audit of its DSR/PBO implementation was found. Treat it as a cross-check, never as sole validator.
- QuantStats' handling of non-daily (H1) annualisation must be configured explicitly; its defaults assume trading-day calendars.

## 3. Backtest / visualisation frameworks with forex realism

### Takeaway
No alternative backtester found offers forex-specific realism (variable spread, swap, session gaps) out of the box beyond what Tembo already has. `bt` is the only maintained portfolio-composition engine worth an isolated trial; PyBroker is technically attractive but licence-trapped; QSTrader, FinQuant and backtrader are dead.

### Cited Findings
- pmorissette/bt: 3,055 stars, pushed 2026-12-11, MIT; composable Algo/Strategy trees, commission hooks and bid/offer cost data support; docs now include an Almgren–Chriss cost-model example — [pmorissette/bt](https://github.com/pmorissette/bt); [bt docs](https://pmorissette.github.io/bt/)
- edtechre/pybroker: 3,734 stars, pushed 2026-12-12, walk-forward ML training/backtesting; licence is **Apache-2.0 with Commons Clause** (GitHub API reports NOASSERTION; README/PyPI state Commons Clause) — sale of a product/service deriving value from the software is barred — [edtechre/pybroker](https://github.com/edtechre/pybroker); [PyBroker licence](https://www.pybroker.com/en/latest/license.html); [lib-pybroker on PyPI](https://pypi.org/project/lib-pybroker/)
- mhallsmoore/qstrader: ~3.5k stars, MIT, but last commit 2024-06-24 (v0.3.0), Python ≤3.12 only, equities/ETF daily-bar oriented — [mhallsmoore/qstrader](https://github.com/mhallsmoore/qstrader); [commits](https://github.com/mhallsmoore/qstrader/commits/master/)
- fmilthaler/FinQuant: last commits Sep 2023 (v0.7.0, 2023-09-03) — [FinQuant commits](https://github.com/fmilthaler/FinQuant/commits/master/)
- mementum/backtrader: 23,904 stars, pushed 2024-08-19, **GPL-3.0** — [mementum/backtrader](https://github.com/mementum/backtrader)
- stefan-jansen/zipline-reloaded: 2,041 stars, pushed 2026-12-02, Apache-2.0, but equities-oriented and its README ecosystem now centres on ML4T Diagnostic — [stefan-jansen/zipline-reloaded](https://github.com/stefan-jansen/zipline-reloaded)

### Inferences
- **Try-later: bt.** Use-case: multi-trial portfolio composition (e.g. blending independent H1 research streams) with cost models — not single-pair H1 signal backtesting, which Tembo already does. Experiment: replay one registered paper trial's signals through `bt` with a per-bar bid/offer cost frame derived from Dukascopy spreads; pass if net curve matches Tembo paper accounting within a pre-set tolerance.
- **Try-later, isolated venv only: PyBroker.** Its walk-forward ML workflow overlaps Tembo's CPCV goals, but the Commons Clause makes it unsafe to embed in a distributed Tembo build. Experiment (research-only, no redistribution): reproduce one LightGBM trial under PyBroker walk-forward; if it cannot beat Tembo's own purged-CPCV verdict, drop it permanently.
- **Avoid:** QSTrader (dead, daily-equities), FinQuant (dead), backtrader (GPL-3 copyleft + stale — GPL would also contaminate a distributed Tembo), zipline-reloaded (wrong asset class, superseded by Diagnostic).

### Gaps
- FinQuant star count was not re-verified (API rate limit); its 2023 last-commit date is verified via commits page.
- None of these engines models MT5 broker symbol specs (tick value, stops level, swap) — forex realism still has to be bolted on by Tembo itself.

## 4. Data: dukascopy-node, tradedesk-marketdata, histdata.com-tools

### Takeaway
dukascopy-node is alive and actively fighting exactly Tembo's problem (Dukascopy 403/throttling — its Oct 2026 releases tighten 403 handling), so trial it immediately against Tembo's written-but-throttled downloader. tradedesk-marketdata is a promising but tiny (3-star) provenance/audit layer over both Dukascopy and HistData. histdata.com-tools is sprawling and heavy — borrow its data-quality checklist, not its runtime.

### Cited Findings
- dukascopy-node: 1,026 stars, pushed 2026-12-02, MIT (package.json/docs; GitHub API licence field reports NOASSERTION), Node ≥20, CLI + library for tick→monthly data incl. forex/gold; changelog 1.51.x (Oct 2026) "tighten 403 handling" and "stop retries after plain HTTP 403" — [Leo4815162342/dukascopy-node](https://github.com/Leo4815162342/dukascopy-node); [CHANGELOG](https://github.com/Leo4815162342/dukascopy-node/blob/master/CHANGELOG.md)
- radiusred/tradedesk-marketdata: 3 stars, Apache-2.0, last commits 2026-10-27 (v2.1.0); downloads Dukascopy `.bi5` ticks *or* HistData monthly ticks into one cache with per-day provenance (`_sources.jsonl`), a bad-tick outlier rule, scale sentry, DST-correct HistData decoding (pre/post 2018-12-16 rules), and a verify tool comparing caches minute-by-minute incl. shift detection — [radiusred/tradedesk-marketdata](https://github.com/radiusred/tradedesk-marketdata); [commits](https://github.com/radiusred/tradedesk-marketdata/commits/main/)
- dmidlo/histdata.com-tools: 30 stars, MIT, last commits 2026-08-20; HistData tick downloader with extensive data-quality checks, but default execution uses a local Temporal orchestration runtime and the README surface is enormous (729 commits, 165 open issues) — [dmidlo/histdata.com-tools](https://github.com/dmidlo/histdata.com-tools)
- tradedesk explicitly warns that the Dukascopy datafeed "becomes unreliable when too many requests are in flight" and recommends `--workers 1` with long read timeouts — i.e. throttling is a feed property, not just a client bug — [tradedesk-marketdata README](https://github.com/radiusred/tradedesk-marketdata)

### Inferences
- **Install-now: dukascopy-node** (npx CLI, Windows fine, CPU-light). Use-case: replace/augment Tembo's throttled Dukascopy path for XAUUSD + majors H1/tick backfill. Experiment proving value: download the same 30-day XAUUSD window via Tembo's downloader and via dukascopy-node at `--workers 1`-equivalent pacing; success = ≥99% bar agreement on overlap after resampling, fewer 403-aborted runs, and elapsed time recorded. Do not expect it to defeat server-side rate limits — the experiment measures handling, not magic.
- **Try-later: tradedesk-marketdata** as the *audit/provenance* layer, not primary downloader. Use-case: verify any dukascopy-node/HistData backfill day-by-day (shift, scale-substitution and bad-tick detection are exactly the failure modes that silently poison H1 research). Experiment: build a 3-month EURUSD cache from HistData, a second from Dukascopy, run `tradedesk-md-verify`; pass if disagreements are explained by its known-defect list rather than unexplained.
- **Avoid as a dependency: histdata.com-tools** (Temporal runtime is disproportionate for a home PC; single-maintainer sprawl). Its data-quality check categories are a useful acceptance checklist to copy into Tembo's ingest gates.

### Gaps
- tradedesk-marketdata's commit history is heavily bot-authored — code quality for the core exporter looks high from the README/docs, but there is no user base to catch edge cases; treat as one-person software.
- HistData tick timestamps involve provider-specific DST eras; tradedesk documents both eras, but Tembo must still validate against Dukascopy overlap before trusting spliced series (both tools warn splicing introduces basis jumps).

## 5. Indicators / features: pandas-ta-classic, stockstats, TA-Lib, tsfresh, ruptures

### Takeaway
pandas-ta-classic is the clear pandas-ta successor (the original repo is gone) and should become Tembo's indicator library. stockstats and TA-Lib are parity oracles, not primary dependencies. tsfresh/ruptures are legitimate later feature/regime experiments — inside folds only.

### Cited Findings
- xgboosted/pandas-ta-classic: 498 stars, pushed 2026-12-12, MIT, 250+ indicators, no TA-Lib C dependency required, PyPI `pandas-ta-classic` — [xgboosted/pandas-ta-classic](https://github.com/xgboosted/pandas-ta-classic). The original `twopirllc/pandas-ta` returns 404 on GitHub (verified via API) and secondary sources report it was taken down in 2025 — [stockmarketstack pandas-ta review](https://stockmarketstack.com/tools/pandas-ta)
- jealous/stockstats: 1,550 stars, pushed 2026-11-17, BSD-3-Clause (PyPI; GitHub API reports NOASSERTION due to LICENSE.txt format) — [jealous/stockstats](https://github.com/jealous/stockstats); [stockstats on PyPI](https://pypi.org/project/stockstats/)
- bukosabino/ta: 5,283 stars, pushed 2026-03-18, MIT — [bukosabino/ta](https://github.com/bukosabino/ta)
- TA-Lib/ta-lib-python: 12,523 stars, pushed 2026-12-05, BSD-2-Clause wrapper around the TA-Lib C library — [TA-Lib/ta-lib-python](https://github.com/TA-Lib/ta-lib-python)
- blue-yonder/tsfresh: 9,504 stars, pushed 2026-11-30, MIT, automated time-series feature extraction — [blue-yonder/tsfresh](https://github.com/blue-yonder/tsfresh)
- alteryx/featuretools: 7,701 stars, **archived**, repo itself states "No longer maintained" — [alteryx/featuretools](https://github.com/alteryx/featuretools)
- deepcharles/ruptures: 2,136 stars, pushed 2026-10-06, BSD-2-Clause, change-point detection — [deepcharles/ruptures](https://github.com/deepcharles/ruptures)

### Inferences
- **Install-now: pandas-ta-classic.** Use-case: standardise the feature set for the next LightGBM trial generation beyond Step 3, replacing ad-hoc indicator code. Experiment: (1) parity-check SMA/EMA/RSI/ATR against stockstats and TA-Lib on XAUUSD H1 sample — pass if max abs diff ≈ 0 after warm-up alignment; (2) register the feature set in the trial registry and re-run purged-CPCV — verdict must be reproducible from registry metadata alone. Critical leakage rule: indicators must be computed causally and any row-shift applied inside folds.
- **Try-later: stockstats / bukosabino/ta** as independent parity oracles (both pure-pandas, Windows-easy).
- **Try-later: ruptures** for causal regime features for the watcher (e.g. volatility regime); **tsfresh** only on a bounded H1 subset — it is CPU-hungry and its default feature extraction is a leakage hazard if applied pre-split.
- **Avoid:** featuretools (archived). **Avoid as primary dep:** TA-Lib C library on Windows (install friction); keep for parity checks in Docker if needed.

### Gaps
- pandas-ta-classic is a community fork of a deleted upstream — bus-factor is a real risk; pin the version and vendor-critical formulas in regression tests.
- No evidence found that any indicator library improves H1 forex/gold predictability — they are feature *plumbing*, and Tembo's Step 1–3 NO_VALIDATED_EDGE stands until a registered trial proves otherwise.

## 6. Risk / portfolio: skfolio, Riskfolio-Lib, PyPortfolioOpt

### Takeaway
skfolio is the best-fit optimiser for Tembo (sklearn-native CV/walk-forward, BSD-3, actively maintained) — but it only matters once Tembo allocates across symbols/trials, so it is try-later, not install-now. Riskfolio-Lib and PyPortfolioOpt are fallbacks; adopting more than one wastes home-PC CPU and maintenance attention.

### Cited Findings
- skfolio/skfolio: 2,759 stars, pushed 2026-12-12, BSD-3-Clause, sklearn-compatible pipelines with walk-forward CV, stress testing and factor models — [skfolio/skfolio](https://github.com/skfolio/skfolio)
- dcajasn/Riskfolio-Lib: 4,663 stars, pushed 2026-11-04, BSD-3-Clause — [dcajasn/Riskfolio-Lib](https://github.com/dcajasn/Riskfolio-Lib)
- PyPortfolioOpt (PyPortfolio/PyPortfolioOpt): 6,228 stars, pushed 2026-07-07, MIT, classical efficient frontier / Black-Litterman / HRP — [PyPortfolioOpt](https://github.com/PyPortfolio/PyPortfolioOpt)

### Inferences
- **Try-later: skfolio.** Use-case: (a) walk-forward allocation across a basket of *paper-validated* trials/symbol pairs with CVaR constraints; (b) stress-testing the companion's aggregate exposure. Experiment: take registered paper-trial return series, run skfolio walk-forward min-risk vs equal-weight; adopt only if out-of-fold drawdown/vol improves net of Tembo's modelled costs — otherwise keep equal-weight simplicity.
- **Try-later (one only): Riskfolio-Lib** if HRP/CVaR formulations not in skfolio are needed. **Avoid adopting PyPortfolioOpt additionally** — overlapping scope, older design.

### Gaps
- With Step 1–3 showing no validated edge, portfolio optimisation currently optimises noise; its value is gated on at least one trial passing purged-CPCV/DSR/PBO.

## 7. Execution bridges, MT5 panels, journaling / companion UX

### Takeaway
For a Windows home PC running MT5 natively, Tembo needs panel/journal *references*, not Linux bridges. EarnForex PositionSizer (Apache-2.0) is a safe sizing-panel reference; LuxAlgo's MIT trade-journal is the only actively maintained self-hosted journal worth piloting. TradingView→MT5 webhook bridges mostly need a *paid* TradingView plan and add a fragile foreground-tab dependency — poor fit for Tembo's on-chart companion model.

### Cited Findings
- EarnForex/PositionSizer: 623 stars, Apache-2.0, commits through 2026-12-12; MT4/MT5 EA that sizes lots from risk %, stop distance, margin and swaps, with optional execution from its panel — [EarnForex/PositionSizer](https://github.com/EarnForex/PositionSizer)
- LuxAlgo/trade-journal: 682 stars, pushed 2026-11-30, MIT, self-hosted (Docker/Node), broker sync incl. MT5 reports, P&L calendar, trade replay — [LuxAlgo/trade-journal](https://github.com/LuxAlgo/trade-journal)
- Eleven-Trading/TradeNote: 994 stars, **GPL-3.0**, last commit 2025-04-14, Parse/MongoDB stack, no MT4/MT5 import in its broker list — [Eleven-Trading/TradeNote](https://github.com/Eleven-Trading/TradeNote); [commits](https://github.com/Eleven-Trading/TradeNote/commits/main/)
- KasperSkytte/tradezulu: 3 stars, pushed 2026-11-12, MIT, Linux/Docker MT5 copier + journal — [KasperSkytte/tradezulu](https://github.com/KasperSkytte/tradezulu)
- lucas-campagna/mt5linux: 245 stars, pushed 2026-12-11, MIT, Wine+RPyC bridge giving Linux Python the MT5 API; RPyC slave service implies arbitrary-code-execution exposure if network-exposed — [lucas-campagna/mt5linux](https://github.com/lucas-campagna/mt5linux)
- abhidp/tradingview-to-metatrader5 (TV2MT5): 106 stars, pushed 2026-06-16, MIT, Windows app copying TradingView executions to MT5 — [abhidp/tradingview-to-metatrader5](https://github.com/abhidp/tradingview-to-metatrader5)
- niiisho/TradingView-MT5-Bridge: 91 stars, pushed 2026-07-14, MIT, but requires a Chrome extension polling a *foreground/visible* TradingView tab — [niiisho/TradingView-MT5-Bridge](https://github.com/niiisho/TradingView-MT5-Bridge)
- dj1p/tradingview-mt5-webhook: 1 star, pushed 2025-07-30, **no licence detected** — [dj1p/tradingview-mt5-webhook](https://github.com/dj1p/tradingview-mt5-webhook)
- allanninal/risk-position-tool: 1 star, source-available under **PolyForm Noncommercial 1.0** (commercial use barred) despite a claimed 200k-case property test — [allanninal/risk-position-tool](https://github.com/allanninal/risk-position-tool)
- A self-hosted journal comparison notes LuxAlgo keeps data in one local SQLite DB and TradeNote had no commits after April 2025 — [Trading Journals on GitHub in 2026](https://proea.app/en/blog/open-source-trading-journal); contradicted on recency only for LuxAlgo, whose API pushed date (2026-11-30) is newer than that article's check.

### Inferences
- **Install-now (references/pilots):** PositionSizer EA on an MT5 *demo* chart to benchmark Tembo companion sizing (Experiment: scripted cases — XAUUSD/EURUSD, min-lot breach, JPY tick-value — compare lot outputs; adopt its rounding-down/min-lot-warning semantics into Tembo). LuxAlgo journal in Docker as the manual-trade journal pilot (Experiment: import one month of MT5 demo history; pass if gold/forex symbols, costs and swap import correctly and replay works offline).
- **Try-later/watch:** tradezulu (only if a Linux/Docker MT5 host is ever wanted); TV2MT5 as webhook-EA design reference.
- **Avoid:** TradeNote (GPL-3 contamination risk for a distributed Tembo + stale + heavy Mongo/Parse stack); mt5linux on Tembo's Windows host (solves a problem Tembo does not have; use only localhost-bound if ever adopted); niiisho bridge (foreground-tab fragility); dj1p (no licence = no rights); allanninal tool (noncommercial licence).
- TradingView webhook bridges generally still require a paid TradingView tier for alerts/webhooks — that recurring cost conflicts with Tembo's free constraint unless TV is already paid for.

### Gaps
- LuxAlgo's hosted upsell (free journal inside its charts) means upstream incentives may drift from the self-hosted MIT build; pin a version and test upgrades in Docker before adopting data.
- No open-source MT5 panel found that also integrates purged-CPCV trial verdicts — that integration remains Tembo-unique work.

## 8. AI / agent frameworks: TradingAgents, FinRL-X — evidence check

### Takeaway
Neither TradingAgents nor FinRL-X provides cost-adjusted forex evidence usable by Tembo. Independent 2026 reproductions show TradingAgents' reported alpha largely evaporates under costs and is not reproducible from the repo; FinRL-X has internal benchmark inconsistencies flagged by auditors. Both are equities/LLM-cost-heavy — avoid as signal sources; at most, borrow the "critic agent" UX pattern for the companion, with every output logged as a trial-registry row.

### Cited Findings
- TauricResearch/TradingAgents: 126,186 stars, pushed 2026-12-12, Apache-2.0 — [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents)
- "The Alpha Illusion" (2026) reproduction: charging commission, token cost, spread and impact drops TradingAgents portfolio Sharpe 0.43→0.22 and claims 35 of 40 system×friction cells unmodelled across major LLM-trading systems — [arXiv:2605.16895](https://arxiv.org/html/2605.16895)
- Claim-audit repo: TradingAgents' paper harness is absent from the repo, its `backtest.py` "is not a portfolio simulator", and its headline Sharpe comes from a 3-month bullish window; FinRL-X shows contradictory Sharpe/drawdown figures between its own tables — [awesome-agentic-trading claim audit](https://github.com/orangejustin/awesome-agentic-trading/blob/main/docs/05-claim-audit.md)
- Reproducibility study (ICAIF 2026): 5 seeded runs of TradingAgents on GOOGL gave 15.8%±4.2% (GPT-4o) vs buy-and-hold 19.1%, differences not statistically significant — [ACM DL proceedings](https://dl.acm.org/doi/full/10.1145/3800973.3801029)
- TradingAgents' own README warns runs are non-deterministic and text feeds reflect the present even in past-dated runs — [TradingAgents](https://github.com/TauricResearch/TradingAgents)
- AI4Finance-Foundation/FinRL-Trading (FinRL-X): 4,025 stars, pushed 2026-09-18, Apache-2.0; official implementation per arXiv:2603.21330 — [AI4Finance-Foundation/FinRL-Trading](https://github.com/AI4Finance-Foundation/FinRL-Trading); [FinRL (legacy)](https://github.com/AI4Finance-Foundation/FinRL) (17,295 stars, pushed 2026-12-12, MIT)
- QuantConnect/Lean: 22,991 stars, pushed 2026-12-11, Apache-2.0 — [QuantConnect/Lean](https://github.com/QuantConnect/Lean)

### Inferences
- **Avoid as evidence/signal:** TradingAgents (no costs, no ledger, non-reproducible, LLM API spend per decision conflicts with free/CPU constraints) and FinRL/FinRL-X (RL training is GPU/time-heavy for a home PC, benchmarks equities-ETF based, audit-flagged inconsistencies, no H1 forex cost-adjusted results found).
- **Try-later (pattern only):** a single local "critic" pass in the Trade Companion that summarises *already-registered* trial evidence — never as a signal generator. Experiment gating it: shadow-log 100 companion suggestions with timestamps, then score them against realised H1 moves net of modelled spread; kill it if it underperforms the no-advice baseline. Without this gate it is decoration.
- **Try-later (heavyweight):** LEAN only if tick-level execution realism ever becomes the bottleneck — its .NET/C# runtime is disproportionate for Tembo's current H1 research scope.

### Gaps
- No 2025–2026 open-source agent/RL framework was found with published, cost-adjusted, out-of-sample *forex H1* results under purged-CPCV/DSR/PBO-style discipline. That absence is itself the finding: Tembo's validation stack remains ahead of the agent-framework literature.
- FinRL-X audit flags come from a community claim-audit repo, not a peer-reviewed venue; treat as "unverified — burden of proof on the framework", not as definitive disproof.

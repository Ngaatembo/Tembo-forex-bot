# Wave 2 — MT5 Strategy Tester Unattended Automation for Tembo

Local facts verified 2026-12-14: `C:\Program Files\MetaTrader 5\terminal64.exe` exists and reports FileVersion 5.0.0.6411; its data folder `%APPDATA%\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075` (per `origin.txt`) contains `MQL5\Experts\...\ApexBreakout.ex5`, and under `bases\MetaQuotes-Demo\ticks\` the only `.tkc` file present was `USDJPY\202612.tkc` — no XAUUSD or EURUSD tick files were downloaded yet (local filesystem check).

## Exact unattended command + ini template that works in 2026 MT5 builds?

### Takeaway
Run `"C:\Program Files\MetaTrader 5\terminal64.exe" /config:<ini>` with a `[Tester]` section containing `Expert`, `Symbol`, `Period`, `Model`, `FromDate`/`ToDate`, `Report`, `ReplaceReport=1`, `ShutdownTerminal=1` and `Visual=0`, after fully closing any running instance from that same install folder — and treat a freshly written, parseable report plus an agent-log "Test passed" line, not the process exit code, as proof of success. Tembo must label MetaQuotes-Demo multi-year results as generated-tick (Model=0-equivalent) screening unless a journal probe proves otherwise, because no reliable source confirms multi-year real-tick depth on MetaQuotes-Demo for XAUUSD/EURUSD.

### Cited Findings
- Official command line: `path_to_platform\terminal64.exe /config:c:\myconfiguration.ini`, with `/login:`, `/profile:` and `/portable` as the other keys; an invalid key assignment falls back to defaults rather than erroring — [MetaTrader 5 Help: Platform Start](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Official `[Tester]` keys and meanings: `Expert` (EA file run in testing/optimization; if absent testing will not run), `ExpertParameters` (file in `MQL5\Profiles\Tester`), `Symbol`, `Period` (default H1), `Login` (emulated account), `Model` (0="Every tick", 1="1 minute OHLC", 2="Open price only", 3="Math calculations", 4="Every tick based on real ticks"; unspecified defaults to Every Tick), `ExecutionMode` (0 normal, -1 random delay, >0 delay ms up to 600000), `Optimization` (0 disabled, 1 slow complete, 2 fast genetic, 3 all Market Watch symbols), `OptimizationCriterion` (0 max balance … 5 balance×Sharpe, 6 custom `OnTester()`, 7 complex), `FromDate`/`ToDate` as `YYYY.MM.DD`, `ForwardMode` (0 off, 1 = 1/2, 2 = 1/3, 3 = 1/4 of period, 4 = custom `ForwardDate`), `Report`, `ReplaceReport`, `ShutdownTerminal`, `Deposit`, `Currency`, `Leverage` (e.g. `1:100`), `UseLocal`/`UseRemote`/`UseCloud`, `Visual`, `Port` — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Official default-parameter fallback chain: if `ExpertParameters` is not set, the tester uses `Expert_name.set` in `MQL5\Profiles\Tester` (auto-saved from the last GUI inputs), and if that file does not exist it uses the EA's coded defaults and optimization is impossible — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Official `Report` semantics: file is created in the platform (data) directory, a relative path such as `\reports\tester.htm` may be given but the subdirectory must exist, no extension means `.htm` for a single test and `.xml` for optimization, unset `Report` means no file is saved, and forward testing writes a second file with a `.forward` suffix (e.g. `tester.forward.htm`) — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Official `ShutdownTerminal=1` closes the platform after testing/optimization completes, and is auto-reset to 0 if the run is manually stopped — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Official tester history preparation: before any test the terminal synchronizes M1 bars and tick data for the selected symbol from the trade server (entire available history on first launch), copies it compressed to the testing agent, which then generates ticks locally or uses actual tick data if available; cross-rate symbols needed for profit/margin conversion (e.g. EURUSD+USDCAD for a USD deposit on EURCAD) are synchronized likewise — [MetaTrader 5 Help: How the Tester Downloads Historical Data](https://www.metatrader5.com/en/terminal/help/algotrading/test_preparation); [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal)
- Practitioner automation repos in 2026 use exactly `/config:` + `ShutdownTerminal=1` + `Visual=0` + `subprocess.run(..., timeout=...)` and collect the report afterwards; one reference warns Build 6061+ writes the report into the data folder and the orchestrator must collect it — [tradermonty/claude-trading-skills: mt5-cli-reference.md](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/references/mt5-cli-reference.md); [1kPips: Running the MT5 Strategy Tester From the Command Line](https://1kpips.com/en/blog/mt5-strategy-tester-command-line)
- Nine experimentally found silent failures on MT5 build 5836 (all returning exit code 0): terminal already running (Windows hands `/config:` to the running instance which ignores it, no log line), another program holding TCP port 3000, absolute `Report` path silently ignored (must be relative to the data folder), UTF-8 BOM corrupting the ini, `terminal64.exe` being a GUI app that returns immediately unless waited on, UTF-16LE reports/logs, no logged-in account refusing tester start, EA inputs only via `.set` named by `ExpertParameters`, and no `.set` passed causing silent reuse of the previous run's inputs — [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit)
- Encoding guidance conflicts across sources (flagged, see Gaps): one 2026 practitioner guide says save the tester ini as UTF-16 (`-Encoding Unicode` in PowerShell) because UTF-8 makes the terminal silently ignore the config and open normally — [tradeapro: Build an MQL5 EA Part 2](https://tradeapro.com/en/blog/sovetnik-mql5-s-nulya-chast-2-tester-iz-komandnoy-stroki); the tradermonty reference says ini files are written as UTF-8 and some builds may require UTF-16 for non-ASCII names — [tradermonty/claude-trading-skills: mt5-cli-reference.md](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/references/mt5-cli-reference.md)
- `ExpertParameters=` is read from `MQL5\Profiles\Tester\`, not `MQL5\Presets\` (where chart-saved sets live); a set the tester cannot find is ignored and the EA runs on defaults, which produced a real-looking report "for settings nobody chose" in one practitioner's first filed run — [1kPips: Running the MT5 Strategy Tester From the Command Line](https://1kpips.com/en/blog/mt5-strategy-tester-command-line)
- Exit codes are not a reliable success signal: a 2018 MQL5 forum thread reports `terminal.exe` returning 0 both for a failed optimization ("no optimized parameter selected") and for a successful one, with no documented command-line exit-code table — [MQL5 Forum 225576](https://www.mql5.com/en/forum/225576); the smizxe toolkit likewise states its silent failures all return exit code 0 on build 5836 — [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit)
- The one documented way to control the terminal process return code is from inside MQL: `TerminalClose(retcode)` / `SetReturnError(retcode)` set the code `terminal64.exe` returns to Windows, readable via `%ERRORLEVEL%` in batch — [MQL5 Book: Programmatically closing the terminal](https://www.mql5.com/en/book/common/environment/env_terminal_close); a 2026 MQL5 article uses the same pattern with `MQL_STARTED_FROM_CONFIG` + `TerminalClose(return_code)` for unattended startup tasks — [MQL5 Articles 20147](https://www.mql5.com/en/articles/20147)
- One 2026 Go CLI wrapper explicitly does not trust the exit code: "MT5 sometimes returns non-zero even on success; check for report file" and marks success if a fresh report exists — [ek-labs/pp-mt5-backtester: backtest.go](https://github.com/ek-labs/pp-mt5-backtester/blob/main/internal/backtest/backtest.go)
- Two copies of the platform cannot run from the same directory; multiple simultaneous copies require installs in different directories — [MetaTrader 5 Help: Platform Start](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Portable mode (`/portable`) stores data in the installation folder instead of `%APPDATA%`, but on a Program Files install it requires administrator rights with UAC disabled, or a writable non-Program-Files folder — [MetaTrader 5 Help: Platform Start, Portable Mode](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Tester time simulation: during testing `TimeLocal()`, `TimeTradeServer()` and `TimeGMT()` all return the same simulated server time deliberately, because server time is not stored locally — [MetaTrader 5 Help: Testing Features](https://www.metatrader5.com/en/terminal/help/algotrading/testing_features); [MQL5 Reference: Testing](https://www.mql5.com/en/docs/runtime/testing)
- Spread in the tester is not modeled but taken from historical data (floating; if historical spread ≤ 0 the last known spread is used), i.e. per-tick bid/ask in real-tick mode and the single spread stored in each M1 bar in generated modes — [MetaTrader 5 Help: Testing Features, Spread Simulation](https://www.metatrader5.com/en/terminal/help/algotrading/testing_features); [MetaTrader 5 Help: Real and Generated Ticks](https://www.metatrader5.com/en/terminal/help/algotrading/tick_generation)
- Commission in the tester is set in Advanced settings (per lot or per deal, money/percent/points, instant/daily/monthly, possibly tiered), with a "Use predefined commissions" option copying the current account's rates; if left zero/unset the tester charges none — [MetaTrader 5 Help: Strategy Testing, Commission](https://www.metatrader5.com/en/terminal/help/algotrading/testing)
- Swap is charged from the symbol's (current) specification, so historical swap is anachronistic; delay is modeled via the Delays/`ExecutionMode` setting — [PositionAlpha: Realistic MT5 Backtests](https://positionalpha.io/blog/mt5-backtest-spread-commission-slippage); [Admiral Markets: How to Backtest an EA](https://admiralmarkets.com/education/articles/automated-trading/backtest-expert-advisor-mt5)
- MetaQuotes-Demo reliability for testing is disputed by MetaQuotes' own forum moderators: "MetaQuotes is not a broker… MetaQuotes-Demo server should not be used for trading and testing… Find the broker for any trading and testing" — [MQL5 Forum 463416](https://www.mql5.com/en/forum/463416); a June 2025 thread reports "no real ticks within a day" journal messages for EURUSD, XAUUSD and USDJPY over June 2024–June 2025 on MetaQuotes-Demo, with non-reproducible results between identical `.set` runs — [MQL5 Forum 489936](https://www.mql5.com/en/forum/489936)
- Downloaded tick history is stored monthly as `.tkc` files under `bases\<server>\ticks\<symbol>\` in the terminal data folder — [MQL5 Book: Working with real tick arrays](https://www.mql5.com/en/book/applications/timeseries/timeseries_ticks_mqltick); [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)

### Tembo ini template (single test, XAUUSD H1 example)

```ini
[Tester]
Expert=ApexBreakout
Symbol=XAUUSD
Period=H1
Model=4
ExecutionMode=0
Optimization=0
ForwardMode=0
FromDate=2023.01.01
ToDate=2026.01.01
Deposit=10000
Currency=USD
Leverage=1:100
Report=reports\tembo_xauusd_h1_2023_2026
ReplaceReport=1
ShutdownTerminal=1
Visual=0
UseLocal=1
UseRemote=0
UseCloud=0

[TesterInputs]
; fixed inputs here, OR omit this section and set ExpertParameters=<name>.set
; (file must exist in MQL5\Profiles\Tester of the data folder)
```

- `Expert=ApexBreakout` is the path relative to `MQL5\Experts` without extension, matching official/paper examples — [MetaTrader 5 Help: Platform Start, Example](https://www.metatrader5.com/en/terminal/help/start_advanced/start); [tradermonty/claude-trading-skills: mt5-cli-reference.md](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/references/mt5-cli-reference.md)
- `Model=4` requests real ticks but the tester silently mixes in generated ticks for minutes without accepted real ticks — [MetaTrader 5 Help: Real and Generated Ticks](https://www.metatrader5.com/en/terminal/help/algotrading/tick_generation); [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)
- `Report=reports\...` requires the `reports` subdirectory to already exist in the data folder, per official docs — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Cross-currency requirement: profit/margin conversion needs cross rates available on the account for the chosen deposit currency — [MetaTrader 5 Help: Platform Start, [Tester], Currency](https://www.metatrader5.com/en/terminal/help/start_advanced/start)

### Tembo unattended command (PowerShell, default non-portable data folder)

```powershell
# 1) Ensure NO terminal64.exe from C:\Program Files\MetaTrader 5 is running
#    (a running instance silently swallows /config: — see silent-failure #0)
if (Get-Process terminal64 -ErrorAction SilentlyContinue) { throw "MT5 running; close it first" }

# 2) Write ini as UTF-16LE with BOM (safest across reported builds; smoke-test first)
$ini = "C:\Users\Kamuriwo\tembo-revival\trials\tembo_trial_001.ini"
Get-Content $ini -Raw | Set-Content $ini -Encoding Unicode   # only if currently UTF-8

# 3) Pre-create the report subfolder in the DATA folder (not the install folder)
$data = "$env:APPDATA\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075"
New-Item -ItemType Directory -Force "$data\reports" | Out-Null

# 4) Launch, wait for the GUI process to actually exit, capture exit code but do not trust it
$p = Start-Process "C:\Program Files\MetaTrader 5\terminal64.exe" `
        -ArgumentList "/config:`"$ini`"" -PassThru -Wait
"exit=$($p.ExitCode)"   # logged for diagnostics only; success = fresh report + log, below

# 5) Success checks (all must hold; see Q2 for log parsing)
#    - $data\reports\tembo_xauusd_h1_2023_2026.htm exists with mtime >= launch time
#    - Tester\Agent-127.0.0.1-3000\logs\<today>.log contains "Test passed" + "final balance"
#    - report parses and its Inputs block matches the intended .set/TesterInputs
```

- Waiting is required because `terminal64.exe` is a GUI application that returns immediately unless the caller waits on the process — [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit)
- First run on a fresh symbol downloads full M1 + tick history and "may take quite a long time"; budget timeouts accordingly (practitioner wrappers use 600s–3600s+) — [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal); [1kPips: Running the MT5 Strategy Tester From the Command Line](https://1kpips.com/en/blog/mt5-strategy-tester-command-line)
- Do NOT add `/portable` to the Program Files install for Tembo: it needs admin rights + UAC disabled there — [MetaTrader 5 Help: Platform Start, Portable Mode](https://www.metatrader5.com/en/terminal/help/start_advanced/start). If parallel instances are ever needed, copy the install to separate writable folders (e.g. `C:\MT5-Tembo\`) and run each copy `/portable`, since two copies cannot run from the same directory — [MetaTrader 5 Help: Platform Start](https://www.metatrader5.com/en/terminal/help/start_advanced/start)

### Inferences
- For this PC (build 6411, Program Files install), the lowest-risk unattended recipe is: non-portable launch, terminal fully closed beforehand, UTF-16LE ini, `Visual=0`, `ShutdownTerminal=1`, relative `Report` under a pre-created data-folder subdir, explicit `ExpertParameters` (or full `[TesterInputs]`) on every run so stale `Expert_name.set` reuse cannot silently change inputs, and success judged by fresh report + agent log + input-block match rather than exit code. Every element of this recipe maps to a cited official key or a cited silent-failure report — [MetaTrader 5 Help: Platform Start](https://www.metatrader5.com/en/terminal/help/start_advanced/start); [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit)
- A smoke test with the built-in MACD Sample EA (short window, `Model=1`) should precede any ApexBreakout trial, because several silent failures (encoding, report path, account-not-specified, port 3000) are detectable in minutes on a tiny run and are all reported to exit 0 — [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit); [ehukaimedia/Metatrader5-CLI: launcher.py](https://github.com/ehukaimedia/Metatrader5-CLI/blob/master/mt5_cli/tester/launcher.py)
- Session-based ApexBreakout presets need an explicit GMT-offset input recorded per trial: in the tester all time functions collapse to simulated server time, so an EA that derives offset from `TimeGMT()-TimeCurrent()` live will get a zero offset in tests — [MetaTrader 5 Help: Testing Features](https://www.metatrader5.com/en/terminal/help/algotrading/testing_features); [MQL5 Book: Time management in the tester](https://www.mql5.com/en/book/automation/tester/tester_time)

### Gaps
- No official MetaQuotes source found that documents `terminal64.exe` tester exit codes or guarantees success/failure semantics for `/config:` tester runs; forum + toolkit evidence says failure also returns 0 — treat exit code as unverifiable/diagnostic only — [MQL5 Forum 225576](https://www.mql5.com/en/forum/225576); [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit)
- INI encoding is genuinely conflicting across 2026-era sources (UTF-16LE-BOM-required vs UTF-8-works) and no official doc states the required encoding; UTF-16LE-BOM is the safer default but MUST be smoke-tested on this exact build 6411 install before trusting a batch — [tradeapro: Build an MQL5 EA Part 2](https://tradeapro.com/en/blog/sovetnik-mql5-s-nulya-chast-2-tester-iz-komandnoy-stroki); [tradermonty/claude-trading-skills: mt5-cli-reference.md](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/references/mt5-cli-reference.md)
- No reliable source found confirming multi-year real-tick availability on MetaQuotes-Demo for XAUUSD or EURUSD; available evidence points the other way (moderator guidance not to test on MetaQuotes-Demo, 2025 missing-real-ticks thread), and the local data folder currently holds no XAUUSD/EURUSD `.tkc` files — [MQL5 Forum 463416](https://www.mql5.com/en/forum/463416); [MQL5 Forum 489936](https://www.mql5.com/en/forum/489936)
- Commission/delay advanced settings have no documented `[Tester]` ini keys in the official config reference (commission is a GUI Advanced-settings feature); whether they are inherited-only from saved terminal state vs settable via ini is unverified — Tembo must record the GUI state assumed and verify commission actually appears in the deals table of every report — [MetaTrader 5 Help: Strategy Testing, Commission](https://www.metatrader5.com/en/terminal/help/algotrading/testing)

## How to verify a run used REAL ticks (quality %, journal checks)?

### Takeaway
Never trust the `Model=4` setting or the report's "History Quality" percentage alone: compute Tembo's real-tick share from the tester/agent journal summary lines (absent + discarded minutes ÷ total minutes), cross-check `real ticks begin from` against the requested window, and only call a run "real-tick" when the journal shows ~0% generated minutes over the whole intended range.

### Cited Findings
- Official real-tick behavior: the tester compares each minute's ticks against its M1 bar (High/Low/Open/Close/volume); on mismatch all ticks for that minute are discarded and generated ticks are used instead, and minutes with an M1 bar but no tick data are likewise generated — [MQL5 Reference: Testing, Using real ticks](https://www.mql5.com/en/docs/runtime/testing); [MetaTrader 5 Help: Real and Generated Ticks](https://www.metatrader5.com/en/terminal/help/algotrading/tick_generation)
- Official History Quality definition: "percentage ratio of correct and incorrect one-minute data"; bars with volume=1 and differing OHLC, plus history gaps, count as incorrect — i.e. it measures M1 data correctness, not the share of minutes executed on broker ticks — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report)
- Measured counterexample (MQL5 article, build 6230, Oct 2026): a real-tick-mode XAUUSD run whose report read "100% real ticks" had, per its journal, real ticks discarded for 33,584 of 46,252 minutes (72.7% generated); an Aug-2025 run read "0% real ticks" with "real ticks begin from 2026.05.04… every tick generation used" — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)
- The journal is where tick provenance is stated: summary lines of the form `<SYM> : <from> - <to>  real ticks absent for N minutes of M total minute bars, every tick generation used` and `real ticks discarded for N minutes of M…`, plus daily lines and tick-price/volume mismatch counts; clean runs print only `real ticks begin from <date>` — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562); [MetaTrader 5 Help: Journal of Testing, Tick sequences](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal)
- Agent/tester logs live in the data folder under `Tester\logs\<date>.log` and `Tester\Agent-127.0.0.1-3000\logs\<date>.log`, are UTF-16LE, and end a successful single test with lines like `Tester final balance …`, `<SYM>,<TF>: N ticks, M bars generated. Test passed in …` and `Tester log file "…" written` — [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal); [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit)
- Tick-depth probe method (measured): run a short no-trade real-tick test dated before the expected history start, read `ticks data begins from`, repeat with earlier dates until two consecutive runs report the same date — the reported date can move between runs as more history syncs — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)
- Presence of monthly `.tkc` files on disk does NOT prove the tester accepted those ticks: in the measured broker-B case every August 2026 `.tkc` file existed while whole days were discarded for tick-price/M1 mismatch — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)
- An agent-side cross-check exists: generated minutes use one fixed spread (the M1 bar's spread) for all their ticks, so an EA counting "bars whose spread changed inside the minute" separates real from generated minutes one-directionally (change ⇒ real; no change ⇒ generated OR a rarely-moving-spread symbol); in measured pairs, real runs showed 15.6%–99.5% spread-change bars vs 0.00% in every generated run — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562); [MetaTrader 5 Help: Testing Features, Spread Simulation](https://www.metatrader5.com/en/terminal/help/algotrading/testing_features)
- Tester preparation syncs M1 then ticks and reports `history data begins from …` / `ticks data begins from …` per symbol, including cross-rate symbols — [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal)
- Practical depth on broker demo servers measured Oct 2026 (NOT MetaQuotes-Demo; two named-broker demo servers, build 6230): tick data began ~30 Mar 2026 (gold/EURUSD) and 22 May 2026 (USDJPY) on one server, 1 Jan 2026 on the other, with generated-minute shares of 86.7%, 9.7%, 17.3% and 55.8% in early ranges — depth is per-server/per-symbol and must be measured, never assumed — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)

### Tembo verification procedure (per symbol, before any "real tick" claim)
1. Depth probe: short `Model=4` run (any no-trade EA or ApexBreakout on a 1-week window) dated well before the target window; record `ticks data begins from` from `Tester\logs\<date>.log` (UTF-16). Repeat with earlier dates until the date stops moving for two consecutive probes — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)
2. Full-range probe: one no-trade `Model=4` run over the exact intended Tembo window; parse the two summary lines and compute `real_tick_share_pct = 100 * (1 - (absent + discarded) / total_minutes)` — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)
3. Gate rule (Tembo policy, inferred): label a trial `tick_source=real` only if `real_tick_share_pct >= 99` AND `ticks data begins from <= FromDate`; label `mixed` with the computed share otherwise; label `generated` if the journal says "every tick generation used" for the whole range. Record report History Quality separately and never substitute it for the share — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report); [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)
4. If the intended multi-year window is mostly generated (expected on MetaQuotes-Demo), Tembo must either shorten the window to the proven real-tick range or explicitly run/record it as Model=0 (Every tick, generated from M1) — a "rough check rather than evidence" for intrabar-sensitive logic — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562); [MetaTrader 5 Help: How the Tester Downloads Historical Data](https://www.metatrader5.com/en/terminal/help/algotrading/test_preparation)

### Inferences
- On this PC today the honest expectation for a multi-year XAUUSD/EURUSD H1 `Model=4` run is a minute-level mix dominated by generated ticks, given: no XAUUSD/EURUSD `.tkc` files exist locally yet, MetaQuotes-Demo real ticks were reported missing for 2024–2025 in practitioner threads, and MetaQuotes moderators advise against testing on MetaQuotes-Demo at all — [MQL5 Forum 489936](https://www.mql5.com/en/forum/489936); [MQL5 Forum 463416](https://www.mql5.com/en/forum/463416) (local `.tkc` inventory: local filesystem check, 2026-12-14)
- History Quality must be stored as `history_quality_pct` (M1-correctness) alongside the journal-derived `real_tick_share_pct`; conflating them is exactly the error the 24562 measurements document (100% HQ with 72.7% generated minutes) — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)

### Gaps
- No published measurement found of MetaQuotes-Demo tick depth (earliest `ticks data begins from`) specifically for XAUUSD/EURUSD in 2026; the only MetaQuotes-Demo journal examples in official help are from 2016 — [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal). Tembo must measure it on this PC with the probe above before any claim.
- Whether build 6411 journals word the absent/discarded summary lines identically to build 6230 is unverified (the 24562 author flags that wording may differ by build) — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)

## How should Tembo count tester runs as trials (optimization passes = trials)?

### Takeaway
Count every distinct parameter-set evaluation as one trial row — a single test is one trial, and each optimization pass is one trial linked to its parent optimization run — but never let the best pass on the optimization window pass a Tembo gate: only a fresh single-test rerun of that exact parameter hash on a held-out window (forward/OOS) counts as a validating trial.

### Cited Findings
- Report file formats by run type: single test → `.htm` (HTML) when no extension is given; optimization → `.xml`; forward results → separate `.forward.htm` file — [MetaTrader 5 Help: Platform Start, [Tester], Report](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Testing reports can be saved as HTML or XLSX and optimization reports as XML (SpreadsheetML) — [MQL5 Articles 5436](https://www.mql5.com/en/articles/5436)
- HTML tester reports are UTF-16LE while optimization `.xml` is UTF-8; a robust reader detects encoding by BOM then NUL-byte density, because naively trying UTF-16 first silently mojibakes UTF-8 files — [tradermonty/claude-trading-skills: mt5_common.py](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/mt5-robot-tester/scripts/mt5_common.py)
- Optimization XML is Excel SpreadsheetML (`urn:schemas-microsoft-com:office:spreadsheet`): parse with `xml.etree.ElementTree`, iterate `Row`/`Cell`/`Data`, honor `ss:Index` for sparse cells — [tradermonty/claude-trading-skills: mt5_common.py](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/mt5-robot-tester/scripts/mt5_common.py)
- Each optimization row is one pass with columns Pass, Symbol, Profit, Result (criterion), Trades, Profit Factor, Expected Payoff, Recovery Factor, Sharpe, Drawdown % plus one column per EA input — [tradermonty/claude-trading-skills: parse_mt5_optimization.py](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/scripts/parse_mt5_optimization.py)
- Single-test HTML reports contain a key/value Results block (Total Net Profit, Gross Profit/Loss, Profit Factor, Recovery Factor, Sharpe Ratio, drawdowns, Total Trades/Deals, win %, consecutive wins/losses, History Quality, Bars, Ticks, LR Correlation…) plus Orders and Deals tables from which balance-by-date series and monthly metrics can be reconstructed — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report); [tradermonty/claude-trading-skills: parse_mt5_report.py](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/mt5-robot-tester/scripts/parse_mt5_report.py); [MQL5 Articles 5436](https://www.mql5.com/en/articles/5436)
- Official metric definitions Tembo should mirror: Profit Factor = Gross Profit / Gross Loss; Recovery Factor = gained profit / maximum drawdown; Sharpe assumes risk-free rate 0; Expected Payoff = average return per deal; History Quality = correct vs incorrect one-minute data ratio — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report)
- Optimization modes/criteria are fixed enums (Optimization 1 slow-complete tests every combination, 2 fast-genetic samples; criterion 6 = custom `OnTester()`) — the mode and criterion are part of trial identity because genetic passes are a subset, not the full grid — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Practitioner registry designs already treat each file-driven job as: write config → run → parse HTML report → append comparable metrics (profit, DD, trades, win rate, PF, expected payoff, avg win/loss, consecutive losses) to a results table, with backtest and forward periods as two separate runs — [rithik279/metatrader5-backtesting-automation](https://github.com/rithik279/metatrader5-backtesting-automation); [FanYueee/MetaTrader5-MCP](https://github.com/FanYueee/MetaTrader5-MCP)
- The tester journal echoes the effective inputs actually used (`testing of <EA> … started with inputs: Param=value…`) — this, not the requested `.set`, is ground truth for what was evaluated — [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal)

### Tembo trial-record mapping (all single-test `.htm` and optimization `.xml` rows)

| Tembo field | Source |
|---|---|
| `trial_id` (uuid) + `parent_run_id` (null for single; set for opt passes) | generated by Tembo runner; opt pass number from XML `Pass` column — [tradermonty/claude-trading-skills: parse_mt5_optimization.py](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/scripts/parse_mt5_optimization.py) |
| `ea_name`, `ea_ex5_sha256`, `mt5_build`, `server` | EA path from ini/report header; hash the `.ex5` file locally; build from `terminal64.exe` FileVersion (5.0.0.6411 locally); server from report Company/journal (`MetaQuotes-Demo`) — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report) |
| `params` (effective inputs dict) + `params_hash` | Inputs block of the report AND journal "started with inputs" lines (must match; mismatch = stale-set silent failure → reject trial) — [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal); [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit). Hash = sha256 of canonical JSON (sorted keys, normalized numbers) |
| `symbol`, `period`, `from_date`, `to_date`, `forward_mode` | ini + report header — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start) |
| `model` (0–4), `execution_mode`, `optimization_mode`, `criterion` | ini `[Tester]` values — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start) |
| `deposit`, `currency`, `leverage` | ini + report Initial Deposit/Leverage — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report) |
| `cost_model` = {spread_source: real-per-tick \| per-M1-bar-fixed, commission_mode + rate, delay_mode, swap_source: symbol-spec-current} | spread/deal commission columns in report must be inspected: commission absent in deals ⇒ rate 0 recorded honestly — [MetaTrader 5 Help: Testing Features, Spread Simulation](https://www.metatrader5.com/en/terminal/help/algotrading/testing_features); [MetaTrader 5 Help: Strategy Testing, Commission](https://www.metatrader5.com/en/terminal/help/algotrading/testing) |
| `gmt_offset_assumed` (hours) | Tembo-supplied EA input for session logic; tester collapses all clocks to simulated server time so offset cannot be derived in-test — [MetaTrader 5 Help: Testing Features](https://www.metatrader5.com/en/terminal/help/algotrading/testing_features) |
| `history_quality_pct`, `bars`, `ticks` | report Results block — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report) |
| `real_tick_share_pct`, `ticks_begin_from`, `tick_source` (real\|mixed\|generated) | journal summary lines (Q2) — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562) |
| `net_profit`, `gross_profit`, `gross_loss`, `profit_factor`, `recovery_factor`, `sharpe`, `expected_payoff`, `dd_balance_max_pct`, `dd_equity_max_pct`, `total_trades`, `total_deals`, `win_pct`, `max_consec_losses`, `ahpr`, `ghpr`, `lr_correlation`, `margin_level_min` | report Results block (single) or per-pass columns (optimization) — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report); [tradermonty/claude-trading-skills: parse_mt5_optimization.py](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/scripts/parse_mt5_optimization.py) |
| `ini_path`, `report_path`, `tester_log_path`, `agent_log_path`, `started_at`, `exit_code_observed` (diagnostic only) | Tembo runner artifacts — [MetaTrader 5 Help: Journal of Testing](https://www.metatrader5.com/en/terminal/help/algotrading/tester_journal) |

Python sketch (stdlib only, no pandas needed for the summary; pandas optional for deals):

```python
# single-test .htm: read bytes -> BOM/NUL detection -> html.parser table rows
#   -> key/value map (strip ':'), numeric parse tolerant of space thousands sep
# optimization .xml: ET.fromstring -> SpreadsheetML Row/Cell/Data (+ ss:Index)
# journal .log: utf-16 decode -> regex absent/discarded/begin/Test passed/final balance
# (encoding + SpreadsheetML handling per tradermonty mt5_common.py, cited above)
```

### Counting rules (Tembo policy, inferred from cited report structures)
- One single-test run = 1 trial. One optimization run = N trials (one per pass row), each with `parent_run_id` set and the full `params` taken from that row's input columns — [tradermonty/claude-trading-skills: parse_mt5_optimization.py](https://github.com/tradermonty/claude-trading-skills/blob/main/plugins/backtesting/skills/mt5-robot-tester/scripts/parse_mt5_optimization.py)
- Dedupe by `params_hash + symbol + period + window + model + cost_model`: rerunning the identical configuration (incl. genetic re-runs that re-evaluate a pass) updates `run_count`/timestamps, it does not mint a new trial — inferred from the official fallback-to-stale-set hazard, which makes hash-on-effective-inputs (not on requested `.set` filename) mandatory — [MetaTrader 5 Help: Platform Start, [Tester]](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Gate eligibility: a pass becomes gate-eligible only after (a) a fresh single-test rerun with identical `params_hash` reproduces it, and (b) a separate forward/OOS single test (its own `.forward.htm` or a second ini with disjoint dates) is recorded — mirroring practitioner two-pass backtest+forward recording — [rithik279/metatrader5-backtesting-automation](https://github.com/rithik279/metatrader5-backtesting-automation); [MetaTrader 5 Help: Platform Start, [Tester], Report](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Reject/quarantine any trial whose report Inputs ≠ journal effective inputs, whose report is stale (mtime < launch), or whose `tick_source` is unlabeled — all three failure shapes are documented silent-failure modes — [smizxe/mt5-agent-toolkit](https://github.com/smizxe/mt5-agent-toolkit)

### Inferences
- Tembo's registry should store metrics exactly as MT5 defines them (PF, Recovery, Sharpe@rf=0, both balance and equity DD) rather than recomputing, because independent recomputation from deals was verified to match all 33 summary figures in one measured report — but recomputing from the Deals table as a cross-check is cheap insurance against parser label drift across builds/locales — [MetaTrader 5 Help: Testing Report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report); [RoboXpert: How to Read an MT5 Report](https://roboxpert.ai/en/guides/read-mt5-strategy-tester-report)
- Because MetaQuotes-Demo multi-year real ticks are unverified, every Tembo trial from this PC must carry `tick_source` + `real_tick_share_pct`; gates that compare trials across different tick sources or windows are comparing different data, per the measured minute-mix behavior — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)

### Gaps
- No official source found for a `.hst` tester-report output from the ini `Report=` key (official semantics produce `.htm`/`.xml`/`.forward.htm` only); `.hst` appears to be a bar-history format, not a tester report — treat any `.hst` expectation as unverified — [MetaTrader 5 Help: Platform Start, [Tester], Report](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
- Whether XLSX tester reports can be produced unattended via ini (vs GUI-only save) is unverified in official docs; Tembo should plan on `.htm` (single) + `.xml` (optimization) only — [MQL5 Articles 5436](https://www.mql5.com/en/articles/5436)
- Exact journal wording on build 6411 (absent/discarded summary lines) is unverified locally; first Tembo smoke run must capture and pin the actual strings before the parser regexes are frozen — [MQL5 Articles 24562](https://www.mql5.com/en/articles/24562)


## Verified end-to-end on this machine (2026-12-14)

A real-tick Strategy Tester smoke test was run and passed. Exact recipe:

1. Close every `terminal64.exe` (Windows hands `/config:` to a running
   instance and silently ignores it otherwise).
2. Pre-create the report directory in the data folder:
   `%APPDATA%\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075\reports`.
3. Write the ini as UTF-16LE (Python `encoding="utf-16"`), `[Tester]` body:

   ```ini
   [Tester]
   Expert=Examples\Moving Average\Moving Average
   Symbol=EURUSD
   Period=H1
   Model=4
   FromDate=2026.12.01
   ToDate=2026.12.12
   Deposit=10000
   Currency=USD
   Leverage=1:100
   Optimization=0
   Report=reports\wave4_smoke.htm
   ReplaceReport=1
   ShutdownTerminal=1
   Visual=0
   ```

4. Run `"C:\Program Files\MetaTrader 5\terminal64.exe" /config:<ini>` and
   wait for exit. Observed: exit code 0 after 47 s.
5. Verify success from artifacts, **not** the exit code:
   - fresh `reports\wave4_smoke.htm` mtime;
   - report text: `Results History Quality: 100% real ticks`, `Bars: 216`,
     `Ticks: 2048211`, `Total Trades: 11`;
   - terminal log: `last test passed with result "successfully finished"`.

`Model=4` needs a `bases\<server>\ticks\<symbol>\<yyyymm>.tkc` file. Both
`EURUSD\202612.tkc` and `USDJPY\202612.tkc` were present locally.

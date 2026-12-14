# Tembo automation roadmap — from advisory cockpit to hands-off execution

Status: draft, 2026-12-14. **Automation is not enabled.** This document
describes the intended path and the guardrails that must hold at every stage.
It is not an authorization to trade, and no stage may be skipped.

## Where Tembo is today

- **Read-only by default.** `ENABLE_LIVE_EXECUTION=false` in
  `.env.selfhost`. The MT5 bridge has `/price`, `/candles`, `/account`,
  `/positions` and **no order-placement endpoint** (`bridge/README.md`).
- **Human-in-the-loop.** Tembo proposes, a person confirms and places the order
  in MT5. The companion panel mirrors the account read-only.
- **No family member can place an order through Tembo**, even with the family
  password; the app has no such button.
- **Research verdict (Wave 4):** 0 of 46 pre-registered trials passed the
  research gates (`research_notes/Paid EA success patterns/wave4_strategy_trials.md`).
  No strategy family is eligible for a forward test, let alone automation.

That last point matters: the roadmap below builds the *machinery* for
automation. It does not create an edge, and it must not be used to paper over
the absence of one.

## The goal, in plain English

The person using Tembo should not need to understand MT5. They should see:

> "Tembo wants to buy EURUSD at 1.0810, stop at 1.0790, target 1.0850,
> risking 0.5% of the account. Approve?"

and, only once explicitly enabled and evidenced, Tembo should place that order,
set the stop and target, and manage the exit — with the same caps and kill
switch a careful human would use.

## Guardrails that stay on until explicitly lifted

These are not optional and are enforced in code, not documentation:

1. **Fail closed.** Missing bridge, stale price, unknown account mode, or a
   failed risk check means *no order*, never a guess.
2. **No duplicate same-direction position** per instrument (existing 409
   behaviour).
3. **Aggregate heat cap 2%** of equity across open risk (existing 422).
4. **Per-trade risk cap 1%**, forward tests half that (0.5%), automation default
   0.5%.
5. **3-loss pause, 6% forward-test drawdown suspension.** No new orders while a
   pause is active.
6. **Live spread veto** on measured p95 (`max(p95, 0.10*ATR)`). No entry into a
   spread spike.
7. **No martingale, grid, averaging-down, hedging, or stop-widening.** Adding to
   a loser or increasing size after losses is refused by policy and by the risk
   layer.
8. **One position per instrument**, one strategy family per instrument.
9. **Everything is logged.** Every intent, approval, rejection, fill, stop
   change and close is written to an append-only audit log with the reason.
10. **The family password is access, not authority.** Family accounts can view;
    only the owner account can enable automation or change risk settings.

## Stages

### Stage 0 — Advisory (today)

- Tembo computes signals, plans and risk; the human places every order in MT5.
- The companion panel mirrors open positions read-only.
- Family members use the same read-only cockpit through the password-gated
  tunnel.

**Exit criteria:** none. This is the safe default and the fallback if anything
below misbehaves.

### Stage 1 — Shadow automation (no orders sent)

- Tembo runs a paper runtime (`ENABLE_PAPER_RUNTIME=true`,
  `ENABLE_SHADOW_TRACKING=true`) on a timer.
- It writes **order intents** (symbol, direction, entry, SL, TP, size, reason,
  risk) and then reconciles them against live prices as if filled.
- The UI shows "Tembo would have done X" and the would-have PnL, clearly
  labelled as simulated.
- No bridge write endpoint exists yet, so this stage cannot place an order even
  if a bug wanted to.

**Exit criteria:** ≥ 3 months of shadow intents that reconcile cleanly, no
duplicate intents, no risk-cap breaches, and a strategy family that already
passed its research gate and forward test. (None has.)

### Stage 2 — Demo execution with per-order confirmation

- The bridge gains a **write endpoint** (`/order`, `/modify`, `/close`) that is
  disabled unless `MT5_BRIDGE_WRITE=true` *and* the account is DEMO.
- Tembo sends an order intent; the UI shows one plain-English confirmation; the
  owner taps Approve; the bridge places it with SL/TP already attached.
- Idempotency: every intent has a unique key; a retry cannot double-place.
- Reconciliation: the bridge reports back the broker ticket; Tembo refuses to
  proceed if the ticket is missing or the fill differs beyond a tolerance.

**Exit criteria:** ≥ 200 confirmed demo orders, zero duplicate orders, zero
unintended positions, and a working kill switch tested in anger.

### Stage 3 — Demo automation without per-order confirmation

- The owner flips a separate switch (`ENABLE_AUTO_EXECUTION=true`) that is
  **only honoured on a DEMO account**.
- Tembo places and manages orders itself, still under every guardrail above.
- The UI shows a persistent "AUTOMATION ON — DEMO" banner and a one-tap pause.
- Daily digest: orders, skipped signals and why, PnL, drawdown, cap usage.

**Exit criteria:** ≥ 6 months / ≥ 200 demo trades consistent with the forward
distribution, no guardrail breach, and a written owner sign-off.

### Stage 4 — Live execution with per-order confirmation

- `ENABLE_LIVE_EXECUTION=true`, `ENABLE_AUTO_EXECUTION=false`.
- The account badge must read REAL; the confirmation step becomes louder
  (type the instrument or re-enter the password) and shows the money at risk.
- Position size starts at micro (0.1–0.25% risk) and only scales after a
  written review.

**Exit criteria:** a live record that matches the demo distribution, no
unexplained slippage, and an owner decision to continue.

### Stage 5 — Live automation (the stated end goal)

- `ENABLE_LIVE_EXECUTION=true` **and** `ENABLE_AUTO_EXECUTION=true` **and** a
  signed `automation-consent.json` (owner, date, strategy family, caps).
- Tembo opens trades, sets SL/TP, trails by the frozen rule, and closes — the
  human no longer needs MT5.
- The kill switch, per-symbol pause, and global "flatten and stop" remain one
  tap away.
- Any change to the strategy, caps or instrument set requires a new consent
  file and resets the clock.

**Entry criteria (all required):** a family that passed research and a full
forward test; ≥ 6 months live-confirmed behaviour; a tested kill switch; an
audit log with no gaps; and an explicit, recorded owner decision. **None of
these exist today.**

## What has to be built

1. **Order-intent model** (symbol, side, entry, SL, TP, size, risk, reason,
   strategy id, idempotency key, expiry). One schema used by shadow, demo and
   live so behaviour is identical.
2. **Bridge write endpoints**, gated by `MT5_BRIDGE_WRITE`, a token, an
   instrument allowlist and a DEMO/REAL guard. Read-only remains the default.
3. **Execution-time risk gate** that re-checks heat, duplicate direction,
   spread, pause state and account mode *at the moment of sending* — not only
   when the plan was made.
4. **Reconciliation loop** that compares intended vs broker state and halts on
   divergence.
5. **Kill switch** (global flatten-and-stop, per-symbol pause) that works even
   if the UI is down.
6. **Append-only audit log** with retention, readable in plain English.
7. **Owner-only controls** in the UI; family accounts are view-only.
8. **A visible automation state banner** so nobody can forget it is on.
9. **Tests**: duplicate-order, stale-price, spread-veto, cap-breach,
   wrong-account-mode, bridge-timeout, and kill-switch drills.

## Explicitly out of scope

- Martingale, grid, averaging-down, hedging, doubling, loss-contingent sizing.
- Widening a stop or removing a stop to avoid a loss.
- Trading an instrument or family that has not passed the frozen research and
  forward gates.
- Silent automation: if automation is on, the UI says so on every screen.
- Giving family members order authority.

## Open decisions for the owner

1. Which account/broker will be the demo execution target, and is the MT5
   Python integration stable there?
2. Is the laptop allowed to be the execution host (it must stay awake), or does
   automation need a small always-on VPS?
3. What is the maximum acceptable live risk per trade and per day (the current
   defaults are 0.5% and 2% heat)?
4. Who besides the owner may pause/flatten (read-only family vs a trusted
   co-admin)?
5. Which single strategy family, if any, should be the first to earn a forward
   test once one passes research?

Until those are answered and a family passes, Tembo stays advisory and the
human confirms every order.

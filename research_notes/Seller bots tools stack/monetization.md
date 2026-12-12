# How trading-bot products are monetized and packaged in 2025-2026 — implications for Tembo (free self-hosted research/paper platform, NO_VALIDATED_EDGE, live execution fail-closed)

## 1. MQL5 Market EA sales and rentals: pricing, activation limits, refund and ratings dynamics

### Takeaway
MQL5 is a $30-minimum, mostly $50-$500 one-off-purchase market (median paid ~$198-$299 in 2026 samples) with optional 1/3/6/12-month rentals, seller-set 5-20 device activations, a 20% MetaQuotes commission, and — critically — no returns on purchases.

### Cited Findings
- MQL5 Market rules: minimum paid price $30; "Products purchased through the Market service can not be returned"; activations minimum 5 including purchase, maximum 20, set by seller and fixed at purchase/rent time — [Source](https://www.mql5.com/en/market/rules)
- MQL5 seller help: "The Market service commission of 20% is charged on purchases. If the sold product price is 100 USD, the Seller receives 80 USD"; minimum price $30; rentals 1, 3, 6 or 12 months — [Source](https://www.metatrader5.com/en/terminal/help/market/market_sell)
- MQL5 Market rules on payments: seller payment frozen one week for approval; 20% commission charged automatically; account blocked and funds returned to buyers for fraud/misleading description — [Source](https://www.mql5.com/en/market/rules)
- Independent 31 Oct 2026 read of first 700 MT5 EAs: 108 free, median paid $197.50, median on first 3 pages $299, none above $999 in sample; 467 of 592 paid in $50-$500 range — [Source](https://roboxpert.ai/en/guides/expert-advisor-cost)
- Same study of 176 paid product pages: median seller allowance 10 activations; 65 of 176 offered rental; median 1-month rent $95 = 40% of purchase price, 3mo 53%, 6mo 61%, 12mo 74% — [Source](https://roboxpert.ai/en/guides/expert-advisor-cost)
- MQL5 rental help: products rented 1/3/6/12 months, seller determines fee/availability, rented EA stops and is removed from chart at expiry, prior rent does not count toward purchase — [Source](https://www.metatrader5.com/en/terminal/help/market/market_rent)
- MQL5 purchase help: activation binds product to computer hardware+OS; activation not linked to a specific trading account/broker or terminal count on that PC; activations not reset on reinstall — [Source](https://www.metatrader5.com/en/terminal/help/market/market_buy#purchases)
- 7 Oct 2026 count cited by RoboXpert: prices $49-$999, median $299 on first 210 EAs; half of rated products had fewer than 10 reviews; 128 of 187 rated had >=4.5 stars — source itself warns 5-star rating does not mean profitable — [Source](https://roboxpert.ai/en/guides/mql5-market-ea-page)
- AlgoVerdict summary of current Market rules (read 9 Nov 2026): seller may demonstrate via video, one-month rental, or Signal monitoring — none required; purchases cannot be returned (IV.14) — [Source](https://algoverdict.com/en/guides/how-to-judge-an-mql5-market-ea)
- Secondary pricing overview: paid MQL5 EAs from $30, listings commonly $125-$1,699 / $299-$999, custom freelance median budgets noted separately, VPS to run EA quoted ~$13-$50/mo — treat upper ranges as vendor/marketing-site claims, not audited sales — [Source](https://www.orionrfx.com/blogs/news/how-much-does-a-forex-robot-cost)

### Inferences
- MQL5 monetizes *distribution + trust mechanics* (in-terminal discovery, protected .ex5 bound to hardware, demo-in-Strategy-Tester, no-refund finality) more than edge proof: rental is explicitly framed by third parties as a way to test execution at your own broker, not profitability — [Source](https://algoverdict.com/en/guides/how-to-judge-an-mql5-market-ea)
- No-refund + small review counts make ratings a weak quality signal; a future Tembo must not copy "no refunds because market does it" without compensating controls (free self-hosted trial already is the trial).
- Rental pricing > purchase price after ~3 monthly renewals (40%/mo median) reveals buyers pay for *time-limited reversibility* / avoiding commitment, not just software — relevant analogue for any Tembo time-boxed paid tier.

### Gaps
- No reliable public data found on actual MQL5 seller revenue distribution, sales-per-EA, refund-via-chargeback rates, or churn/rental-renewal rates. Seller "income" screenshots/claims in marketing material are unverifiable and were not treated as evidence.
- No primary source found quantifying how often MQL5 delists products for misleading backtests beyond the rule text allowing removal/rating lowering — [Source](https://www.mql5.com/en/market/rules)

## 2. Subscription signal / coach services (Telegram/Discord/Whop): monthly fees, churn, and what is actually bought

### Takeaway
Retail signal/coach access demonstrably transacts at roughly $30-$150/mo cluster (with $200-$500+ VIP/lifetime outliers) even though win-rate claims are self-reported and unverifiable; sellers themselves describe churn >15-20%/mo as a pricing/value-mismatch signal — but there is no audited churn series for the category.

### Cited Findings
- Seller-guide pricing claim: most sustainable Telegram forex signal channels $30-$150/mo single-tier, premium/VIP $200-$500/mo with live calls/coaching/faster delivery; standard tier $30-$79, VIP $150-$500 — seller marketing guide, not audited market data — [Source](https://crmchat.ai/blog/price-forex-signal-subscription-plan-telegram)
- Same guide's churn heuristic: ">15-20% monthly cancellation" signals price/value mismatch; <10% free-to-paid conversion and refund/dispute spikes as diagnostics — heuristic, not measured industry churn — [Source](https://crmchat.ai/blog/price-forex-signal-subscription-plan-telegram)
- Live example pricing (ForexSignals.io VIP page, Oct 2026): $26.99/week, $74.99/mo, $179.99/3mo, $399.99/yr, $799.99 lifetime; sells exact entry/SL/targets and trade management, "cancel anytime" — [Source](https://forexsignals.io/vip)
- Independent 2026 count of one crypto-signal marketplace (141 days): median paid feed ~$14.99/mo, median paid feed 1 subscriber, 27 of 39 paid feeds <=5 subscribers, top feed 89.1% of gross billing — shows extreme winner-take-most distribution on that venue, not Telegram generally — [Source](http://uwuu.ai/blog/copy-trading-signals)
- Whop-focused seller guide (Sep 2026 re-check): trading alerts cluster $50-$150/mo, $500-$1,500 lifetime, $30-$50 weekly common; annual at 8-10x monthly "retain best" — seller advice, not audited retention — [Source](https://digitalsellerguide.com/sell/trading-alerts)
- Telegram seller tooling: subscription bots charge via seller's own Stripe and auto-approve/remove members on expiry/cancel — [Source](https://grouptizer.com/blog/sell-trading-signals-telegram)
- Sublaunch seller guide: typical structure monthly + cheaper yearly to reduce cancellations after a losing week, or signals-only vs signals+group/course/calls tiers; worked Stripe economics at $49/$99/$199 — [Source](https://sublaunch.com/blog/sell-trading-signals-telegram)
- Cost framing: $80/mo = 96% annual drag on a $1,000 account, 9.6% on $10,000 — arithmetic illustration, useful for honest Tembo positioning — [Source](https://chainrated.com/guides/trading/what-a-signal-subscription-costs-your-account)
- Review aggregators repeatedly flag claimed 80-98% win rates as self-reported/marketing, with premium Telegram prices roughly $40-$750/mo in samples checked — [Source](https://memeburn.com/best-crypto-signals-telegram/); contradicted in reliability by [Source](https://plisio.net/crypto/best-crypto-signals) which notes most claimed win rates are not audited.

### Inferences
- Traders pay for delivery format and accompaniment — exact entry/SL/TP, trade management/lot-size help, speed, community access, a person to ask — at least as much as for a proven edge; the $74.99/mo example monetizes "every trade we take, sent straight to your phone" plus management, not a journal — [Source](https://forexsignals.io/vip)
- Lifetime deals ($500-$1,500 Whop alerts; $799.99 example) create operator-vanish and recurring-cost mismatch risk explicitly warned by seller guides ("Don't sell lifetime access: your costs are recurring") — [Source](https://grouptizer.com/blog/sell-trading-signals-telegram)
- For Tembo: selling *signals, entries, or win-rate-adjacent coaching* crosses toward regulated advice/copy-trading (see §7) and contradicts NO_VALIDATED_EDGE. The sellable residue is the non-signal layer: alerts about *the user's own* plan/rules, journaling, discipline checks (see §3, §8).

### Gaps
- No reliable, audited category-wide churn, refund, or chargeback rate for Telegram signal sellers was found. All churn figures above are seller-guide heuristics or single-venue counts.
- Telegram/Discord member counts are not paying-subscriber counts; aggregator subscriber numbers should not be converted to revenue without verification.

## 3. SaaS journaling / companion tools for manual traders — closest analogue to Tembo's Trade Companion/watcher

### Takeaway
This is the proven honest-pricing analogue: $15-$99/mo (most $26-$50/mo effective) for auto-import, analytics, psychology/discipline tracking, replay/backtesting, and AI review — with *no claim to trade for the user* — sustained for years by TradeZella, Edgewonk, Tradervue and peers.

### Cited Findings
- TradeZella official help (pricing updated 14 July 2026): Essential $35/mo or $315/yr, Pro $59/mo or $531/yr, Ultra $99/mo or $891/yr; 25% annual saving; tiers differ by accounts (1/50/unlimited), AI credits, replay, AI agents, automated backtests — [Source](https://help.tradezella.com/en/articles/8911582-our-pricing)
- TradeZella: no free plan/trial listed on pricing page; terms described by reviewers as all payments final/non-refundable; first price rise in 3 years ($29->$35, $49->$59) — [Source](https://optionsstack.com/tools/tradezella); [Source](https://www.tradezella.com/blog/tradezella-pricing)
- Edgewonk official pricing: $35/mo or $197/12mo (~$16.42/mo annual), *same features on both*, unlimited journals/accounts/trades, psychology tracking/Tiltmeter, MT4/MT5 auto-sync; 14-day 100% money-back guarantee — [Source](https://edgewonk.com/pricing?hsLang=en)
- Tradervue official pricing: Silver $29.95/mo, Gold $49.95/mo, unlimited imports/accounts on paid, Gold adds exit analysis, commissions/fees support, risk tracking/mentoring; free tier historically 30 trades/mo cited by comparisons (current page wording less clear — flag) — [Source](https://www.tradervue.com/site/pricing); [Source](https://patternswizard.com/edgewonk-review)
- Comparison checked Nov-Dec 2026: TradesViz free Basic (3,000 executions/mo stocks-only in one comparison) then Pro ~$14.99-$19.99/mo; Trademetria Basic $169/yr; TraderSync, Kinfo, StonkJournal etc. cluster $10-$25/mo entry — pricing gates are imports, accounts, history length, advanced reports — [Source](https://patternswizard.com/best-trading-journal); [Source](https://traderalternatives.com/blog/best-trading-journals)
- TradeZella value props checked Dec 2026: 500+ broker/prop integrations auto-sync, 300+ reports, manual backtesting, trade replay, AI review reports/agents, Prop Firm Sync, community/mentor Spaces — i.e. workflow + accountability, explicitly "isn't a broker… analyzes results" — [Source](https://propfirmbridge.com/trading-tools/tradezella); [Source](https://optionsstack.com/tools/tradezella)

### Inferences
- Demonstrated willingness to pay without edge: (a) saved time (auto-import vs spreadsheets), (b) discipline/psychology feedback (Tiltmeter, rule-break costing, session reviews), (c) risk overlay (drawdown/P&L, prop-firm rule tracking), (d) replay/backtest of *own* trades, (e) community/mentor accountability. None requires claiming future profitability.
- Price architecture to copy (honestly, not the levels blindly): free/manual tier -> paid auto-sync/analytics tier -> higher tier gated by accounts, AI credits, history, replay depth, support SLA. Edgewonk's flat "no tiers, 14-day refund" vs TradeZella's tiered AI-credit model are both viable templates; a refund window is a trust differentiator vs MQL5 no-returns.
- Tembo differentiator vs these SaaS: self-hosted/free core + on-chart guidance + paper/research watcher, no cloud custody of trade history. That maps to data-sovereignty/privacy buyers journals cannot serve — but self-hosting shifts support burden to seller (see §5-6).

### Gaps
- No public audited MRR, churn, or ARPU for TradeZella/Edgewonk/Tradervue found; "100,000+ traders" type claims on vendor blogs are marketing — [Source](https://www.tradezella.com/blog/tradezella-pricing)
- No reliable data found on how many journal subscribers actually improve expectancy vs merely lapse after a losing month; do not claim journaling improves P&L.

## 4. Prop-trading tools and broker invoice/copy services

### Takeaway
Prop-specific value is sold as *rule-compliance tooling* (drawdown limits, evaluation tracking, trade copying between own accounts) inside journals and copiers, not as a standalone proven-edge product in sources found; broker "invoice/account management" style services sit in the regulated discretionary-management zone, not software.

### Cited Findings
- TradeZella markets Prop Firm Sync on all plans and positions Essential for "beginner traders, both personal and prop firm," Pro/Ultra for multi-account prop traders — [Source](https://help.tradezella.com/en/articles/8911582-our-pricing)
- Tradervue/Edgewonk comparisons list unlimited prop-firm accounts as a journal feature; Edgewonk explicitly unlimited prop accounts — [Source](https://edgewonk.com/pricing?hsLang=en)
- FCA distinction cited in secondary explainers: copying *your own* trades across your own accounts (trade copier) = your plan/execution; copying *another trader* automatically = portfolio management (see §7) — [Source](https://quantcrawler.com/learn/what-is-copy-trading)
- Stripe lists "Funded prop trading" as prohibited for its payments (see §6) — sellers of evaluations/challenges cannot assume mainstream checkout — [Source](https://stripe.com/legal/restricted-businesses)

### Inferences
- A Tembo-compatible prop-adjacent feature is a *personal rule watcher* (daily loss, max drawdown, news/held-over-weekend flags on the user's own paper/live-manual accounts) — factual reporting on user-set limits, not discretionary trading.
- Broker invoice/copy/managed-account monetization (taking % or fees to trade others' accounts, MAM/PAMM-style) is not a software sale; IOSCO/FCA material treats much scam "copy trading" as unlicensed investment management via MAM/PAMM — [Source](https://www.iosco.org/library/pubdocs/pdf/IOSCOPD793.pdf)

### Gaps
- No reliable primary pricing found in this pass for standalone prop-firm journaling add-ons, futures trade copiers (e.g. per-account/month), or broker IB/invoice-copy fee schedules, and no broker ToS clause specifically governing *resale of signals* was retrieved. Treat those sub-questions as unanswered, not as "no market exists."
- No verified source found that prop firms permit third-party watcher/companion software on funded accounts; any future Tembo prop claim needs firm-by-firm ToS check.

## 5. Payment and packaging infrastructure sellers actually use

### Takeaway
Sellers stack three separate layers: (1) merchant-of-record/checkout (Paddle/Lemon Squeezy/Gumroad/Whop/Stripe), (2) licence-key/entitlement system (Keygen/Cryptlex or MQL5's built-in binding), (3) delivery model (cloud SaaS vs Docker self-hosted open-core). Fees differ by ~3x, and licence SaaS is a fixed monthly cost MPC sellers must reach volume to justify vs % commission.

### Cited Findings
- **Paddle (MoR):** 5% + 50c per checkout transaction, no monthly fee, includes payments/checkout/billing, global tax compliance, fraud/chargeback handling and buyer support; custom pricing for high-volume or <$10 products — [Source](https://www.paddle.com/pricing); MSA confirms 5% of SRP + $0.50, invoicing by bank transfer 3.5% — [Source](https://www.paddle.com/legal/terms)
- **Paddle extras:** chargeback up to $20/GBP20/EUR20 (kept even if won), currency conversion +2% to +3% over mid-market, $15 international wire, 10% Checkout Recovery on recovered checkouts — per MSA summaries checked Nov-Dec 2026 — [Source](https://leverprice.com/blog/paddle-fees)
- **Lemon Squeezy (MoR, Stripe-owned):** 5% + 50c base, no monthly fee, +1.5% international, +1.5% PayPal, +0.5% subscriptions, +5% recovered carts, +3% affiliate referrals; chargeback $15 in one fee table — [Source](https://www.lemonsqueezy.com/pricing); [Source](https://docs.lemonsqueezy.com/help/getting-started/fees?utm)
- **Lemon Squeezy status conflict — flag before relying:** multiple Dec 2026 secondary sources citing its docs say new sign-ups closed 16 Nov 2026 and processing stops 31 Mar 2027 in favour of Stripe Managed Payments — [Source](https://www.swell.is/content/lemon-squeezy-pricing); [Source](https://goodpay.dev/articles/lemon-squeezy-pricing); contradicted by another Dec 2026 comparison stating "no shutdown announced" — [Source](https://adlega.com/compare/paddle-pricing/). Verify live at lemonsqueezy.com before choosing.
- **Gumroad (MoR since 1 Jan 2025):** 10% + 50c direct + card processing 2.9% + 30c on top; 30% flat on Discover marketplace sales (processing included); drops to 5% + 50c direct after $20,000 paid sales in a calendar month — [Source](https://gumroad.com/pricing); [Source](https://gumroad.com/help/article/66-gumroads-fees)
- **Whop:** 2.7% + 30c domestic card, no monthly/platform fee on current pricing page, +1.5% international, +1% currency conversion, $15 dispute, optional billing 0.5% / orchestration 0.8% / tax-remittance 2%; some app pages add +3% for Discord/Telegram/TradingView apps (not on main pricing page — flag) — [Source](https://digitalsellerguide.com/sell/trading-alerts); [Source](https://www.tagada.io/processors/whop/fees); [Source](https://withflintpay.com/fees/whop)
- **Stripe direct:** standard US 2.9% + 30c cited in seller guides; cheapest processing but seller is merchant of record and bears VAT/sales-tax + dispute burden — [Source](https://sublaunch.com/blog/sell-trading-signals-telegram)
- **Keygen (licence keys, not payments):** Cloud free Dev tier (100 active licensed users in current comparisons), paid Std tiers from ~$99/mo (Std1/1,000 ALU) rising to $299-$999/mo; self-hosted Community Edition free, Enterprise Edition paid licence key + 30-day trial; accepts Docker self-hosting; payments/tax separate (connect Stripe/Paddle yourself) — [Source](https://keygen.sh/pricing); [Source](https://keygen.sh/docs/self-hosting); [Source](https://www.itserva.com/blog/best-license-management-software-for-manufacturers/)
- **Keygen cost caution:** one comparison notes Capterra still lists older $49-$399 tiers vs current $99+ tiers — verify live calculator before budgeting — [Source](https://www.capterra.com/p/168916/Keygen); contradicted on current entry price by [Source](https://www.itserva.com/blog/best-license-management-software-for-manufacturers/)
- **Cryptlex alternative (indicative):** licence-platform comparison lists Starter $100/mo, Growth $300/mo, Business $600/mo — [Source](https://www.itserva.com/blog/best-license-management-software-for-manufacturers/)
- **MT5 protection:** on MQL5 Market, protection is platform-provided (secure per-buyer .ex5 bound to hardware/OS activation); off-market sellers must bring own licensing (account-binding, expiry, revocation) — a licence-vendor blog argues flat licensing beats 20% commission above low volume — seller marketing, use only for structure — [Source](https://licensefort.com/blog/mql5-market-vs-selling-independently-commission-math); [Source](https://www.mql5.com/en/market/rules)
- **Open-core / Docker pattern:** free self-hosted core forever, paid hosted or enterprise tier for SSO/RBAC/audit/support/SLA — examples: Tolgee free Docker up to 10 seats, paid self-hosted Enterprise by usage with SSO/support — [Source](https://tolgee.io/pricing/self-hosted); Langfuse free MIT self-hosted core, custom-priced Self-Hosted Enterprise — [Source](https://langfuse.com/pricing-self-host); LiteLLM free self-hosted, Enterprise annual by request volume for SSO/SCIM/audit/SLA — [Source](https://www.litellm.ai/pricing)

### Inferences
- For a solo Tembo seller, Keygen/Cryptlex flat fees ($99+/mo) only make sense after roughly (flat fee / per-sale saving vs 20% MQL5 or 10%+ Gumroad) sales — e.g. at $199 price, saving 15pts vs MQL5 = $30/sale, breakeven ~4 sales/mo before payment fees. Below that, %-of-sale MoR/marketplace is rational despite margin loss.
- Open-core precedent fits Tembo exactly: keep research/paper core free self-hosted (Docker), charge for *hosting convenience, updates, support SLA, multi-user/SSO/audit, data-retention, extra history/AI credits* — never for a live-trading edge. Tolgee/Langfuse/LiteLLM all gate governance/support, not core function — [Source](https://tolgee.io/pricing/self-hosted)
- "Lexicon" licence system named in brief: no reliable pricing/product source found under that exact name in trading-software context; do not budget around it without a primary URL (gap).

### Gaps
- Lexicon (licence-key) — no verifiable product/pricing found; possibly Cryptlex/LicenseSpring-class tool misnamed.
- Independent (off-MQL5-Market) MT5 EA licence vendors' real prices/fees and crack/support rates — only marketing-structure sources found.
- Paddle/Lemon/Gumroad/Whop eligibility for a Zimbabwe-based seller and for "trading software" category — each MoR has unsupported-country lists and risk reviews; not verified for Tembo's jurisdiction in this pass (see §7).

## 6. Unit economics sellers actually bear

### Takeaway
Headline price is NOT margin: expect 3-8% payment/MoR fees on mainstream rails (5.5-15%+ on Gumroad/MQL5 at low prices/volume), $15-$20 per chargeback kept even when won, plus hosting/API/support time that — for self-hosted — is transferred to the buyer but returns as support tickets.

### Cited Findings
- Worked MoR math: Paddle/Lemon 5% + 50c = 10% on $10, 6.7% on $29, 5.5% on $100; Lemon surcharges stack (non-US PayPal subscription $29 = $2.97 / 10.2%) — [Source](https://www.swell.is/content/lemon-squeezy-pricing); [Source](https://leverprice.com/blog/paddle-fees)
- Gumroad direct $29 card sale: fees $4.54 (15.7%) after 10% + 50c + 2.9% + 30c; Discover $29 keeps only $20.30 — [Source](https://aistackguides.com/blog/gumroad-pricing-2026)
- MQL5: 20% commission ($100 sale -> $80 seller) before withdrawal-method fees (forum examples cite card withdrawal 1 + 1.5%, WebMoney 2% in MQL5 payments article) — [Source](https://www.metatrader5.com/en/terminal/help/market/market_sell); [Source](https://www.mql5.com/en/articles/302)
- Whop $100 domestic sale: $3.00 at headline 2.7% + 30c, rising to ~$6.30 (6%) with billing/orchestration/tax add-ons; disputes $15, early alerts $29 — [Source](https://www.tagada.io/processors/whop/fees)
- Stripe prohibited/restricted list: funded prop trading prohibited; investment/brokerage services restricted (sales-team approval); "get rich quick"/predatory investment marketing prohibited — journals/software not named but judged on marketing claims; approval can be revoked — [Source](https://stripe.com/legal/restricted-businesses); [Source](https://www.zeyla.com/post/does-stripe-allow-prop-firms)
- Journal SaaS cost drivers visible in pricing: AI credits capped per tier (TradeZella 500/1,500/3,000), automated backtest runs capped (0/10/100), accounts capped (1/50/unlimited) — i.e. sellers meter the expensive inputs (LLM, compute, data) rather than charging flat unlimited — [Source](https://help.tradezella.com/en/articles/8911582-our-pricing)
- EA running cost passed to buyer: VPS ~$13-$15/mo MQL5 built-in to $25-$50+/mo third-party in one 2026 overview — seller-side equivalent is support for users' VPS/Docker failures — [Source](https://www.orionrfx.com/blogs/news/how-much-does-a-forex-robot-cost)

### Inferences
- Sustainable Tembo pricing (if ever) must meter AI/companion compute and history length like TradeZella, or keep companion fully local/self-hosted so marginal cost to seller is ~zero and price is for updates/support/hosting.
- Refund policy is a unit-economics lever: Edgewonk 14-day refund trades a small refund rate for conversion/trust — [Source](https://edgewonk.com/pricing?hsLang=en); MQL5 no-returns pushes risk to pre-sale rental/demo and still leaves chargeback exposure off-platform. For a Zim-based solo seller, offshore-card chargebacks ($15-$20 each + lost sale) can erase 3-10 low-price sales.
- No source found supports seller claims like "X sales = $Y passive income" from EA/signal marketing; treat all such claims as unverifiable advertising.

### Gaps
- No audited hosting/API cost per journal/companion user (broker-sync maintenance is often the dominant hidden cost — integrations break) found; TradeZella reviews citing broken syncs are anecdotal — [Source](https://kagels-trading.com/blog/tradezella-review)
- No category chargeback-rate benchmark (basis points) found from a primary processor for trading software/signals.

## 7. Legal and regulatory lines: financial advice vs software, disclaimers, jurisdiction risks

### Takeaway
The line is functional, not labelled: auto-executing or recommending-trades-for-a-person = regulated advice/portfolio management in UK/EU/US frameworks; purely factual tools the user controls trade-by-trade = guidance/software. Disclaimers do not reclassify a de-facto personal recommendation, and Zimbabwe retail context adds exchange-control + unlicensed-scheme risk rather than a safe harbour.

### Cited Findings
- **FCA copy trading:** automatic copy/mirror trading (client chooses signal provider, provider executes without further client intervention) = portfolio management requiring FCA authorisation; client-set parameters (amount, loss limit) do NOT change this; if client must confirm each trade, not portfolio management but advice/RTO may still apply — [Source](https://www.fca.org.uk/firms/copy-trading)
- **ESMA (2023):** supervisory briefing on copy-trading services under MiFID II (information, costs/charges, product governance) — [Source](https://www.esma.europa.eu/press-news/esma-news/esma-provides-guidance-supervision-copy-trading-services)
- **FCA personal recommendation definition:** recommendation re a particular investment, presented as suitable for that person or based on their circumstances, not issued exclusively to the public; purely factual information without opinion/course-of-action suggestion is not advice merely because user feeds it into own decisions — [Source](https://www.fca.org.uk/firms/helping-firms-provide-more-support-customers-making-investment-decisions); [Source](https://handbook.fca.org.uk/handbook/PERG/8/30B.html)
- **FCA advice boundary:** unauthorised person giving investment advice breaches s.19 FSMA general prohibition (criminal offence); automated/semi-automated systems do not remove suitability responsibility — [Source](https://www.fca.org.uk/firms/helping-firms-provide-more-support-customers-making-investment-decisions); [Source](https://handbook.fca.org.uk/handbook/cobs9a/cobs9as2)
- **IOSCO (May 2025):** regulators report scam "copy trading" often actually unlicensed MAM/PAMM investment management; FCA concerned about finfluencers promoting offshore CFD/advice/discretionary services — [Source](https://www.iosco.org/library/pubdocs/pdf/IOSCOPD793.pdf)
- **Payments ≠ legality:** Stripe may refuse/revoke even legal-seeming trading education if marketed with profit promises (get-rich-quick prohibition) — [Source](https://stripe.com/legal/restricted-businesses)
- **Zimbabwe — SECZ investment advisors:** SECZ licensing page requires indemnity cover, capital adequacy, audited financials, $2,000 application / $1,000 renewal fees, fit-and-proper personnel — i.e. advising/managing for others in Zim is a licensed activity — [Source](https://seczim.co.zw/licensing-requirements/investment-advisors)
- **Zimbabwe — forex structure:** multiple 2026 guides agree SECZ/RBZ do not license retail forex brokers as a class; Zimbabweans trade via offshore brokers (FCA/CySEC/ASIC/FSCA/CMA-regulated), exchange-control (RBZ, SI 109/1996; 2025 FX guidelines) governs moving funds abroad, and RBZ has warned against Ponzi/"trade for you" schemes — secondary guides, verify with RBZ/SECZ primary law before acting — [Source](https://www.chweya.com/best-forex-brokers-in-zimbabwe); [Source](https://www.rbz.co.zw/documents/Regulations_Acts/2025/Guidelines_to_Authorised_Dealers_and_their_Clients_on_Foreign_Exchange_Transactions_8_Aug_2025_FXD4.pdf); [Source](http://www.dailyforex.com/forex-brokers/best-forex-brokers/zimbabwe)

### Inferences
- Tembo stays safest while: live execution fail-closed, user must confirm/decide every manual trade, companion output is factual about the *user's own* plan/data ("you planned risk 1%; this setup is 2.4%"), no "buy gold now" signals, no suitability presentation, no profit/win-rate marketing. Copying that framing from FCA factual-information guidance is an inference, not legal advice — [Source](https://www.fca.org.uk/firms/helping-firms-provide-more-support-customers-making-investment-decisions)
- Marketing language is a regulatory + payments trigger: backtest curves presented as accounts, pip-profit claims, and lifetime-signal promises are what MQL5 rules penalise, FCA finfluencer work targets, and Stripe prohibits — [Source](https://www.mql5.com/en/market/rules); [Source](https://www.iosco.org/library/pubdocs/pdf/IOSCOPD793.pdf)
- Zimbabwe seller risk is two-sided: (a) selling *advice/management* to Zim clients without SECZ licence, (b) receiving offshore card payments under exchange-control/tax rules. Selling *software to the world* from Zim is a different activity from advising Zim traders — but needs local legal confirm; this note is not that advice.

### Gaps
- No broker ToS primary text found on (i) resale/redistribution of signals, (ii) third-party companion/watcher software on live accounts, (iii) EA/copy restrictions by broker — most brokers restrict EA/copy to own-account use and prohibit signal resale/account sharing in practice, but unverified here.
- No CySEC/SEC (US) primary classification retrieved in this pass beyond FCA/ESMA; US CTA/investment-adviser analysis for signal sellers remains a gap for any US-facing sale.
- No primary SECZ/RBZ text retrieved defining where "software/watcher" ends and "investment adviser" begins in Zim law — the SECZ licensing page lists advisor requirements but not a software exclusion — [Source](https://seczim.co.zw/licensing-requirements/investment-advisors)

## 8. What Tembo could legitimately sell one day WITHOUT claiming a trading edge

### Takeaway
Sell the journal/companion/hosting layer proven in §3 — time saved, discipline visibility, risk-rule factual alerts on the user's own trades, replay/research workflow, updates and support — priced like journals ($15-$50/mo effective) or open-core hosting tiers, with live execution remaining fail-closed and no signals/profit claims. This is a research conclusion only; Tembo stays free/self-hosted now per brief.

### Cited Findings
- Journal analogues prove payment for non-edge value at $16-$50/mo effective: Edgewonk $197/yr flat with 14-day refund; Tradervue $29.95/$49.95; TradeZella $35/$59/$99 gated by accounts/AI/replay/backtests — [Source](https://edgewonk.com/pricing?hsLang=en); [Source](https://www.tradervue.com/site/pricing); [Source](https://help.tradezella.com/en/articles/8911582-our-pricing)
- Open-core precedent: free Docker core, paid tier sells hosting/updates/support/SSO/audit/SLA not core features — [Source](https://tolgee.io/pricing/self-hosted); [Source](https://langfuse.com/pricing-self-host); [Source](https://www.litellm.ai/pricing)
- MoR economics for a future paid tier: Paddle 5% + 50c all-in incl. tax/chargeback handling vs Gumroad 10% + 50c + 2.9%/30c direct (30% Discover) vs Whop 2.7% + 30c headline (+ add-ons) — choice drives net price — [Source](https://www.paddle.com/pricing); [Source](https://gumroad.com/help/article/66-gumroads-fees); [Source](https://www.tagada.io/processors/whop/fees)
- Licence infrastructure if self-hosted paid: Keygen CE free self-hosted / EE paid key, Cloud from ~$99/mo at 1,000 ALU — overkill until volume justifies; MQL5-style device activation is platform-bound and not portable to a Docker/Python Tembo — [Source](https://keygen.sh/pricing); [Source](https://keygen.sh/docs/self-hosting)

### Inferences
- Honest future Tembo tiers consistent with all evidence (illustrative structure, NOT a launch plan or price recommendation):
  - **Free self-hosted (now):** research + paper + companion/watcher on user's own machine/data; user brings broker/VPS/AI keys. Marginal seller cost ~0; support via community/docs.
  - **Paid hosted convenience (one day):** managed Tembo cloud/Docker hosting, automatic updates/backups, longer history retention, multi-device sync — charge for operations (open-core pattern), meter AI credits if companion AI is seller-hosted (TradeZella pattern).
  - **Paid support/teams:** priority support SLA, onboarding/help installing Docker, multi-user/mentor read-only views (Tradervue mentor pattern), audit/export — never trade signals, copy trading, or managed accounts.
  - **Paid licence for self-hosted enterprise features:** SSO/RBAC/audit log/retention policies (Tolgee/Langfuse pattern) via Keygen-class keys only after volume.
- Pricing guardrails from evidence: anchor at journal band ($19-$49/mo monthly, ~25% annual discount, 14-day refund à la Edgewonk) rather than signal band ($75-$500/mo) — signal-band pricing implies signal-band promises Tembo must not make. Avoid lifetime deals (recurring hosting/AI costs) — [Source](https://grouptizer.com/blog/sell-trading-signals-telegram)
- Red lines to keep the product sellable: no buy/sell signals, no auto-copy, no live execution, no win-rate/pip-income marketing, no suitability language ("right for you"), no holding client funds/credentials beyond user's own broker keys on user's own host. Each red line maps to a cited FCA/Stripe/MQL5 trigger above.

### Gaps
- Willingness-to-pay specifically for *self-hosted* companion/watcher (vs cloud journals) among Zim/African retail traders: no survey/pricing data found; cloud-journal prices cannot be assumed to transfer to self-hosted Docker buyers who must bear VPS/maintenance.
- MoR eligibility/payout feasibility for a Zimbabwe-based seller (Paddle/Lemon/Gumroad/Whop supported-country and banking rules) and exchange-control treatment of software subscription receipts: not verified in this pass — blocking gap before any future sale.
- Whether "on-chart guidance" phrasing in a given UI risks being read as a personal recommendation in UK/EU/Zim law: needs jurisdiction-specific legal review of actual screens/copy; no such review exists in sources found.

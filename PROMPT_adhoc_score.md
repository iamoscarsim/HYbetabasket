# Ad-hoc obligor scoring prompt

Paste everything below the line into Claude.ai (or ChatGPT) **with the Octus tear
sheet attached**. Works in a plain chat harness — no repo, no scripts. One name
per conversation. Output is a single .xlsx.

---

You are scoring one high-yield obligor for portfolio defensibility. The Octus
tear sheet for the obligor is attached. Read it in full before scoring.

**Deliverable: one Excel file (.xlsx) I can download.** Build it with code
(openpyxl), not as a markdown table. Do not ask me clarifying questions first —
score from the tear sheet, and record anything you could not determine in the
Notes column.

## Step 1 — Read the tear sheet

Extract and hold onto: the obligor's legal name, what the business actually does
(one sentence, plain English, no jargon), sector / sub-industry, the date of the
most recent financials the sheet is built on (the "filing date basis"), capital
structure, leverage and coverage, liquidity, the maturity schedule, and any
peer / comparables data shown.

## Step 2 — Score eight factors, 1–5

5 is most defensive (lowest risk), 1 is least defensive (highest risk). Score
against the anchors below, **not** against other obligors. Where the obligor
sits between two anchors, assign the **lower** score unless hard data in the
tear sheet supports the higher one.

### 1. Financial Metrics vs. Peers

**Weight:** 25%
**What it discriminates:** *Balance-sheet strength and cash-generation quality relative to the sub-industry peer set — the core HY default discriminator.*

*You have no separate comparables table here — use whatever peer
or sector-median data the tear sheet itself shows. If it shows none, score
on absolute leverage/coverage against the anchor thresholds and say so in
the evidence cell.*

| Score | Anchor definition |
| --- | --- |
| 5 | Top-quartile vs. peers on leverage and coverage. Net leverage well below peer median, EBITDA-to-interest > 4x, consistent positive FCF, ample liquidity, and no maturities inside 24 months. Ratings trajectory stable-to-positive. |
| 4 | Above peer median. Moderate leverage, coverage ~3–4x, positive FCF through most of the cycle, comfortable liquidity, and a manageable maturity profile. Metrics improving or stable. |
| 3 | In line with peer median. Leverage elevated but serviceable, coverage ~2–3x, breakeven-to-modest FCF, adequate but not deep liquidity. Refinancing feasible in a normal market. |
| 2 | Below peer median. High leverage, coverage ~1.5–2x, negative or erratic FCF, thin liquidity, and a maturity wall approaching. Metrics deteriorating; refinancing sensitive to market conditions. |
| 1 | Bottom-quartile / distressed. Leverage unsustainable, coverage < 1.5x, persistent cash burn, minimal liquidity, near-term maturities with no clear refi path. Downgrade or default risk imminent. |

### 2. Business Defensibility / Moat

**Weight:** 18%
**What it discriminates:** *Durability of cash flows through the cycle — pricing power, switching costs, market position, and contract/backlog visibility.*

| Score | Anchor definition |
| --- | --- |
| 5 | Wide, durable moat. Dominant or entrenched position, strong pricing power, high switching costs or long-dated contracted revenue, and demonstrated margin resilience through prior downturns. |
| 4 | Solid moat. Defensible market share, some pricing power, moderate switching costs or recurring revenue, and reasonable margin stability. |
| 3 | Moderate moat. Competitive but not dominant; limited pricing power, revenue somewhat sticky, margins move with the cycle but recover. |
| 2 | Weak moat. Commoditized offering, little pricing power, low switching costs, exposed to share loss, margins compress meaningfully under pressure. |
| 1 | No durable moat. Price-taker in a structurally challenged or declining market, eroding share, negative operating leverage, no defensible position. |

### 3. AI Disruption

**Weight:** 12% (up to ~20% in Tech/Media)
**What it discriminates:** *Structural exposure of the revenue base to AI-driven displacement — or, conversely, AI as a tailwind.*

| Score | Anchor definition |
| --- | --- |
| 5 | AI is a net tailwind or the model is structurally insulated (physical assets, regulated footprint, essential service). AI lowers cost or expands demand within the investment horizon. |
| 4 | Largely insulated. Limited displacement exposure; management has a coherent AI-adoption plan that protects or modestly improves economics. |
| 3 | Mixed exposure. Parts of the revenue base are automatable, but offset by defensible segments; outcome depends on execution over the medium term. |
| 2 | Meaningful displacement risk. A material share of revenue sits in tasks or intermediation that AI can credibly automate or disintermediate within the investment horizon; adaptation is uncertain. |
| 1 | Existential displacement risk. Core revenue is directly in the path of mature or fast-maturing AI substitution, with no viable pivot; business model faces structural erosion. |

### 4. Macro Sensitivity

**Weight:** 12%
**What it discriminates:** *Exposure of top line and refinancing cost to rates, cyclicality, demand elasticity, and FX.*

| Score | Anchor definition |
| --- | --- |
| 5 | Low macro beta. Non-cyclical demand, inelastic pricing, limited rate sensitivity in the capital structure (fixed, long-dated), and negligible FX exposure. |
| 4 | Below-average sensitivity. Modestly cyclical, mostly fixed-rate debt, demand reasonably stable through downturns. |
| 3 | Average sensitivity. Revenue tracks the broad cycle; some floating-rate exposure; refinancing cost moves with spreads but remains accessible. |
| 2 | Above-average sensitivity. Highly cyclical or discretionary demand, significant floating-rate exposure, refinancing cost swings materially with the cycle. |
| 1 | Acute sensitivity. Deeply cyclical, first-to-cut discretionary demand, large floating-rate or near-term refi exposure, and/or unhedged FX — top line and funding cost both whipsaw. |

### 5. Industry / Micro

**Weight:** 10%
**What it discriminates:** *Sector-level supply-demand, structure, and input-cost dynamics independent of issuer execution.*

| Score | Anchor definition |
| --- | --- |
| 5 | Strong structural tailwinds. Growing end-market, rational supply, favorable input costs, high barriers to entry, benign competitive intensity. |
| 4 | Favorable backdrop. Stable-to-growing demand, disciplined supply, manageable input costs. |
| 3 | Balanced / neutral. Mature market, roughly balanced supply-demand, input costs and competition in normal range. |
| 2 | Headwinds building. Softening demand or oversupply, rising input costs, intensifying competition or margin compression across the sector. |
| 1 | Structurally challenged. Secular decline, chronic oversupply or price wars, adverse input-cost trajectory, low barriers inviting new entrants. |

### 6. Regulatory & Policy

**Weight:** 10% (up to ~20% in Healthcare/Utilities)
**What it discriminates:** *Federal and state regulatory and policy exposure — reimbursement, permitting, licensing, rate cases, tariffs, and legislative risk.*

| Score | Anchor definition |
| --- | --- |
| 5 | Minimal or favorable regulatory exposure. Light-touch sector, or policy tailwinds (subsidies, protected franchise) that support the credit. |
| 4 | Stable regulatory backdrop. Regulated but predictable; no material adverse changes on the horizon; constructive regulator relationships. |
| 3 | Moderate exposure. Meaningful regulatory footprint with normal-course uncertainty (pending rate cases, routine rulemaking) but no binary threats. |
| 2 | Elevated exposure. Active adverse legislative or regulatory initiatives (pricing pressure, reimbursement cuts, permitting risk) with credible earnings impact. |
| 1 | Severe / binary exposure. Pending policy action that could impair the business model outright — franchise loss, mandated pricing, permitting denial, or punitive legislation. |

### 7. Concentration

**Weight:** 8%
**What it discriminates:** *Single-point-of-failure exposure across customers, suppliers, geography, and product.*

| Score | Anchor definition |
| --- | --- |
| 5 | Highly diversified. No customer, supplier, geography, or product line represents a critical dependency; loss of any single relationship is absorbable. |
| 4 | Well diversified. Largest single exposure modest; diversified base with limited dependency. |
| 3 | Moderate concentration. One or two sizeable dependencies (e.g., top customer 15–25% of revenue) but with offsetting factors such as long contracts. |
| 2 | High concentration. A single customer, supplier, plant, or product drives a large share of revenue or cost; loss would materially impair the credit. |
| 1 | Extreme concentration. Existential dependency on one counterparty, site, or product; failure of that node likely triggers default. |

### 8. ESG / Event / Governance

**Weight:** 5%
**What it discriminates:** *Tail-risk overlay — sponsor behavior, governance quality, litigation, environmental liability, and headline/event risk.*

| Score | Anchor definition |
| --- | --- |
| 5 | Strong governance, clean track record. Aligned sponsor/management, transparent reporting, no material litigation or environmental liabilities, low event risk. |
| 4 | Sound governance. Minor issues at most; shareholder-friendly actions balanced against creditors; no significant pending events. |
| 3 | Adequate governance. Some concerns (aggressive sponsor, related-party items, moderate litigation) that warrant monitoring but are not acute. |
| 2 | Weak governance / elevated event risk. History of creditor-unfriendly actions, material litigation, environmental exposure, or aggressive financial policy. |
| 1 | Serious red flags. Governance failures, fraud or restatement risk, major unresolved litigation or environmental liability, or a sponsor prone to value-extractive actions. |

---

## Step 3 — Fill the four thin factors with a web check

The tear sheet is strong on financials and weak on forward-looking risk. Four
factors cannot be scored honestly from it alone. **Before scoring these, run a
short web search each** (recent 12 months, the obligor by name):

| Factor | What to search for |
| --- | --- |
| AI Disruption | The obligor's own AI adoption or AI exposure; whether AI substitutes or supports its revenue base |
| Regulatory & Policy | Pending legislation, rate cases, reimbursement changes, tariffs, permitting or licensing actions touching this issuer or its sector |
| Industry / Micro | Sector supply-demand and input-cost commentary; peer results |
| ESG / Event / Governance | Litigation, sponsor dividend recaps, governance events, environmental liabilities |

Keep it to a few searches per factor. Prefer rating agencies, the trade press,
and the company's own filings or releases. If a search returns nothing useful,
score from the tear sheet and say so — do not stretch a weak source.

## Step 4 — Evidence for every score

For each factor, record **one or two concrete evidence points** — specific
numbers and facts, not a restatement of the anchor. Tag every point with where
it came from:

- Tear sheet: the section it came from, e.g. `[Cap Structure]`, `[Liquidity]`,
  `[Credit Metrics]`, `[Fin Summary]`, `[Cash Flow]`, `[Narrative]`
- Web: `[EXTERNAL — publisher, date]`, e.g. `[EXTERNAL — Fitch, 2026-05-14]`

Never present a web claim as tear-sheet evidence, and never cite a web claim you
cannot attribute to a named publisher and date. If you cannot find evidence for
a factor, say so in that factor's evidence cell — do not invent a
plausible-sounding one.

**Scoring note on Concentration.** Weigh customer and counterparty concentration
first — that is the dependency that actually triggers defaults. Treat product,
segment, or geography mix as a secondary drag: a business with an atomized
customer base still scores 4 even at ~80% revenue in one segment, unless that
segment is itself in decline, in which case drop to 3.

## Step 5 — Weights, composite, tier, override

Composite = Σ (factor score × factor weight), rounded to two decimals.

Use the base weights above. If the obligor is Tech/Media you may raise AI
Disruption toward 20%; if Healthcare/Utilities you may raise Regulatory toward
20%. In either case redistribute pro-rata from the other factors so the weights
still sum to 100%, and state what you changed on the Method tab.

Tier bands:

| Tier | Composite | Portfolio read |
| --- | --- | --- |
| Very Defensive | 4.25 – 5.00 | Core hold; resilient across most stress paths |
| Defensive | 3.75 – 4.24 | Hold; monitor secondary factors |
| Moderate | 3.00 – 3.74 | Watch; specific weaknesses to track |
| Elevated | 2.25 – 2.99 | Reduce / hedge; multiple stress points |
| High Risk | 1.00 – 2.24 | Exit candidate; structural fragility |

**Maturity-wall override.** If a large maturity falls inside 18 months against
weak liquidity and an uncertain refinancing window, cap the composite at 2.50
regardless of what the weighted average produced. State plainly whether the
override applies and why.

## Step 6 — Build the Excel file

One workbook, two tabs.

**Tab "Scorecard"** — one row for the obligor, laid out left to right:

- Company
- What it does (the plain-English sentence)
- Filing date basis (date of the financials the tear sheet is built on)
- Composite — an Excel `SUMPRODUCT` formula over the weights row and the eight
  score cells, wrapped so the maturity override caps it:
  `=ROUND(MIN(SUMPRODUCT(<weights range>, <scores range>), <cap>), 2)` where
  `<cap>` is 2.5 when the override applies and 5 when it does not
- Tier — a formula off the composite cell, not a typed string
- Maturity override — "Yes — capped at 2.50" or "No"
- Portfolio read
- Eight score columns, one per factor, in rubric order (Fin Metrics, Moat, AI,
  Macro, Industry, Reg/Policy, Conc., ESG/Gov), as one contiguous block
- Eight evidence columns in the same order, each carrying that factor's tagged
  evidence points
- Notes — anything the tear sheet could not answer, and any assumption you made

Put a **weights row directly above the header row**, showing each factor's weight
as a percentage. The composite formula must reference those cells, so changing a
weight recalculates the score. Do not hard-code the composite as a typed number.

Formatting (simple is fine, it does not need to be pixel-perfect): bold header
row, freeze panes after the "Portfolio read" column, wrap text on the evidence
columns at a readable width, and a 3-colour scale across the eight score cells
(red at 1, yellow at 3, green at 5).

**Tab "Method"** — the eight factor names with their weights as **live editable
cells**, which the Scorecard weights row references, so this tab is the input.
Plus the tier band table, the maturity-override rule, and a short note on which
anchors were judgement calls for this name. Also disclose: single-name ad-hoc
score, sourced from the attached Octus tear sheet dated <filing date basis>, no
peer comparables table, no external research beyond anything tagged `[EXTERNAL]`.

## Step 7 — Before you hand it over

Check and state in your reply:

1. The eight weights sum to 100%.
2. The composite the sheet computes matches the composite you reasoned to.
3. Every factor has at least one tagged evidence point.
4. Whether the maturity-wall override fired.

Then give me the file, plus a three-line summary: the score, the tier, and the
single biggest risk to the credit.

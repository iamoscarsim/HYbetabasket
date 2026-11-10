# High-Yield Portfolio Defensibility Framework

*Obligor Scoring Rubric — 1–5 Anchor Definitions per Factor*

---

## How to Use This Rubric

Each obligor is scored 1–5 on all eight factors, where 5 is most defensive (lowest risk) and 1 is least defensive (highest risk). Anchor definitions below describe the observable conditions for scores 5, 4, 3, 2, and 1. Where an obligor sits between two anchors, assign the lower (more conservative) score unless hard data supports the higher one.

The composite is the weighted average of the eight factor scores, using the base weights below or the sector-adjusted weights from the overlay matrix. Map the composite to the tier bands, then apply the maturity-wall override before finalizing.

```
Composite = Σ ( Factor Score × Factor Weight )
```

*Range 1.00–5.00. Round to two decimals before tier mapping.*

### Tier Bands

| Tier | Composite range | Portfolio read |
| --- | --- | --- |
| Very Defensive | 4.25 – 5.00 | Core hold; resilient across most stress paths |
| Defensive | 3.75 – 4.24 | Hold; monitor secondary factors |
| Moderate | 3.00 – 3.74 | Watch; specific weaknesses to track |
| Elevated | 2.25 – 2.99 | Reduce / hedge; multiple stress points |
| High Risk | 1.00 – 2.24 | Exit candidate; structural fragility |

### Base Factor Weights

Neutral reference vector. Apply the sector overlay matrix to redistribute weight by sector; each column still sums to 100%.

| Factor | Base weight |
| --- | --- |
| 1. Financial Metrics vs. Peers | 25% |
| 2. Business Defensibility / Moat | 18% |
| 3. AI Disruption | 12% |
| 4. Macro Sensitivity | 12% |
| 5. Industry / Micro | 10% |
| 6. Regulatory & Policy | 10% |
| 7. Concentration | 8% |
| 8. ESG / Event / Governance | 5% |
| **Total** | **100%** |

---

## Factor Anchor Definitions

### 1. Financial Metrics vs. Peers

**Base weight:** 25%
**What it discriminates:** *Balance-sheet strength and cash-generation quality relative to the sub-industry peer set — the core HY default discriminator.*

| Score | Anchor definition |
| --- | --- |
| 5 | Top-quartile vs. peers on leverage and coverage. Net leverage well below peer median, EBITDA-to-interest > 4x, consistent positive FCF, ample liquidity, and no maturities inside 24 months. Ratings trajectory stable-to-positive. |
| 4 | Above peer median. Moderate leverage, coverage ~3–4x, positive FCF through most of the cycle, comfortable liquidity, and a manageable maturity profile. Metrics improving or stable. |
| 3 | In line with peer median. Leverage elevated but serviceable, coverage ~2–3x, breakeven-to-modest FCF, adequate but not deep liquidity. Refinancing feasible in a normal market. |
| 2 | Below peer median. High leverage, coverage ~1.5–2x, negative or erratic FCF, thin liquidity, and a maturity wall approaching. Metrics deteriorating; refinancing sensitive to market conditions. |
| 1 | Bottom-quartile / distressed. Leverage unsustainable, coverage < 1.5x, persistent cash burn, minimal liquidity, near-term maturities with no clear refi path. Downgrade or default risk imminent. |

**The peer set.** The obligor's Octus Comparables table is captured each run and
reproduced on the scorecard's Comps tab — peer names, their leverage and
coverage, the peer median, and where the subject sits. It is reference evidence,
not an input: Factor 1 is scored against the anchors above as it always has
been, and the Comps tab exists so a reader can see the peer context behind a
score rather than infer it. Peer sets vary in size (some obligors have nine
peers, some one), so the tab records N alongside every median.

### 2. Business Defensibility / Moat

**Base weight:** 18%
**What it discriminates:** *Durability of cash flows through the cycle — pricing power, switching costs, market position, and contract/backlog visibility.*

| Score | Anchor definition |
| --- | --- |
| 5 | Wide, durable moat. Dominant or entrenched position, strong pricing power, high switching costs or long-dated contracted revenue, and demonstrated margin resilience through prior downturns. |
| 4 | Solid moat. Defensible market share, some pricing power, moderate switching costs or recurring revenue, and reasonable margin stability. |
| 3 | Moderate moat. Competitive but not dominant; limited pricing power, revenue somewhat sticky, margins move with the cycle but recover. |
| 2 | Weak moat. Commoditized offering, little pricing power, low switching costs, exposed to share loss, margins compress meaningfully under pressure. |
| 1 | No durable moat. Price-taker in a structurally challenged or declining market, eroding share, negative operating leverage, no defensible position. |

### 3. AI Disruption

**Base weight:** 12% (up to ~20% in Tech/Media)
**What it discriminates:** *Structural exposure of the revenue base to AI-driven displacement — or, conversely, AI as a tailwind.*

| Score | Anchor definition |
| --- | --- |
| 5 | AI is a net tailwind or the model is structurally insulated (physical assets, regulated footprint, essential service). AI lowers cost or expands demand within the investment horizon. |
| 4 | Largely insulated. Limited displacement exposure; management has a coherent AI-adoption plan that protects or modestly improves economics. |
| 3 | Mixed exposure. Parts of the revenue base are automatable, but offset by defensible segments; outcome depends on execution over the medium term. |
| 2 | Meaningful displacement risk. A material share of revenue sits in tasks or intermediation that AI can credibly automate or disintermediate within the investment horizon; adaptation is uncertain. |
| 1 | Existential displacement risk. Core revenue is directly in the path of mature or fast-maturing AI substitution, with no viable pivot; business model faces structural erosion. |

### 4. Macro Sensitivity

**Base weight:** 12%
**What it discriminates:** *Exposure of top line and refinancing cost to rates, cyclicality, demand elasticity, and FX.*

| Score | Anchor definition |
| --- | --- |
| 5 | Low macro beta. Non-cyclical demand, inelastic pricing, limited rate sensitivity in the capital structure (fixed, long-dated), and negligible FX exposure. |
| 4 | Below-average sensitivity. Modestly cyclical, mostly fixed-rate debt, demand reasonably stable through downturns. |
| 3 | Average sensitivity. Revenue tracks the broad cycle; some floating-rate exposure; refinancing cost moves with spreads but remains accessible. |
| 2 | Above-average sensitivity. Highly cyclical or discretionary demand, significant floating-rate exposure, refinancing cost swings materially with the cycle. |
| 1 | Acute sensitivity. Deeply cyclical, first-to-cut discretionary demand, large floating-rate or near-term refi exposure, and/or unhedged FX — top line and funding cost both whipsaw. |

### 5. Industry / Micro

**Base weight:** 10%
**What it discriminates:** *Sector-level supply-demand, structure, and input-cost dynamics independent of issuer execution.*

| Score | Anchor definition |
| --- | --- |
| 5 | Strong structural tailwinds. Growing end-market, rational supply, favorable input costs, high barriers to entry, benign competitive intensity. |
| 4 | Favorable backdrop. Stable-to-growing demand, disciplined supply, manageable input costs. |
| 3 | Balanced / neutral. Mature market, roughly balanced supply-demand, input costs and competition in normal range. |
| 2 | Headwinds building. Softening demand or oversupply, rising input costs, intensifying competition or margin compression across the sector. |
| 1 | Structurally challenged. Secular decline, chronic oversupply or price wars, adverse input-cost trajectory, low barriers inviting new entrants. |

### 6. Regulatory & Policy

**Base weight:** 10% (up to ~20% in Healthcare/Utilities)
**What it discriminates:** *Federal and state regulatory and policy exposure — reimbursement, permitting, licensing, rate cases, tariffs, and legislative risk.*

| Score | Anchor definition |
| --- | --- |
| 5 | Minimal or favorable regulatory exposure. Light-touch sector, or policy tailwinds (subsidies, protected franchise) that support the credit. |
| 4 | Stable regulatory backdrop. Regulated but predictable; no material adverse changes on the horizon; constructive regulator relationships. |
| 3 | Moderate exposure. Meaningful regulatory footprint with normal-course uncertainty (pending rate cases, routine rulemaking) but no binary threats. |
| 2 | Elevated exposure. Active adverse legislative or regulatory initiatives (pricing pressure, reimbursement cuts, permitting risk) with credible earnings impact. |
| 1 | Severe / binary exposure. Pending policy action that could impair the business model outright — franchise loss, mandated pricing, permitting denial, or punitive legislation. |

### 7. Concentration

**Base weight:** 8%
**What it discriminates:** *Single-point-of-failure exposure across customers, suppliers, geography, and product.*

| Score | Anchor definition |
| --- | --- |
| 5 | Highly diversified. No customer, supplier, geography, or product line represents a critical dependency; loss of any single relationship is absorbable. |
| 4 | Well diversified. Largest single exposure modest; diversified base with limited dependency. |
| 3 | Moderate concentration. One or two sizeable dependencies (e.g., top customer 15–25% of revenue) but with offsetting factors such as long contracts. |
| 2 | High concentration. A single customer, supplier, plant, or product drives a large share of revenue or cost; loss would materially impair the credit. |
| 1 | Extreme concentration. Existential dependency on one counterparty, site, or product; failure of that node likely triggers default. |

### 8. ESG / Event / Governance

**Base weight:** 5%
**What it discriminates:** *Tail-risk overlay — sponsor behavior, governance quality, litigation, environmental liability, and headline/event risk.*

| Score | Anchor definition |
| --- | --- |
| 5 | Strong governance, clean track record. Aligned sponsor/management, transparent reporting, no material litigation or environmental liabilities, low event risk. |
| 4 | Sound governance. Minor issues at most; shareholder-friendly actions balanced against creditors; no significant pending events. |
| 3 | Adequate governance. Some concerns (aggressive sponsor, related-party items, moderate litigation) that warrant monitoring but are not acute. |
| 2 | Weak governance / elevated event risk. History of creditor-unfriendly actions, material litigation, environmental exposure, or aggressive financial policy. |
| 1 | Serious red flags. Governance failures, fraud or restatement risk, major unresolved litigation or environmental liability, or a sponsor prone to value-extractive actions. |

---

## Overrides & Adjustments

### Maturity-Wall Override (applied after the composite)

Regardless of sector or computed composite, if a large maturity falls inside 18 months against weak liquidity and an uncertain refinancing window, cap the composite at 2.50 (Elevated or worse). The overlay adjusts emphasis; this override enforces a floor on refinancing reality — the dominant near-term default driver in HY.

### Confidence Flagging

Attach a confidence level to each factor score based on input provenance, then surface a blended obligor-level confidence so a high composite built mainly on soft inputs is visibly distinguished from one anchored in hard financials.

- **High** — hard, current financial data (filings, covenant compliance, audited metrics). Typically Financial Metrics and Concentration.
- **Medium** — a mix of reported data and structured qualitative judgment (Business Defensibility, Macro, Industry).
- **Low** — largely qualitative or model-inferred (AI Disruption, forward Regulatory/Policy). Flag prominently where these carry up-weighted sector influence.

### Scoring Discipline

- Score against the anchors, not against other obligors — peer ranking is already captured inside the Financial Metrics factor.
- When between two anchors, take the lower score unless hard data supports the higher one.
- Document the one or two evidence points driving each factor score so the composite is auditable and reproducible.
- These weights and anchors are a defensible starting calibration, not empirically fitted. Back-test against a historical HY default/downgrade set and treat both weights and anchor thresholds as tunable parameters.

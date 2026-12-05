# Research proposal 3 for CQG PokerBots

Use the updated reference as the main challenger in six-seat tests. Fix two implementation problems before spending more time tuning exploit thresholds. The steal cannot collect its first observation from either shipped baseline, and the geometric policy can open the turn for 12 times the pot in the shallow-pot lines it targets. Keep both experimental switches off until their behavior and contribution are measurable. [Bot](bot.py) · [Competition rules](spec.md)

## What was tested

The tested current working copy had bot SHA-256 `e9d39300ad65664c31934eb2ac56433a51db445352b3f59be6dd5fd34e6c81d2` and evaluator SHA-256 `b4f4df7670352b36d65499d7032342e929e6e05910783a663e1a67ef2b0581e6`. The starter kit rules were byte-for-byte identical to the repository spec. The kit uses the real hand engine, subprocess protocol and one-second action timeout locally, without the live CPU and memory sandbox, round clock or reseating. The spec scores net chip P&L after buy-ins across three 22-minute rounds. [Spec](spec.md) · [Starter runner](pokerbots-starter/local_match.py)

```sh
python3 -B evaluate_bot.py --test
python3 -B evaluate_bot.py --blind-defense
python3 -B evaluate_bot.py --reference
python3 -B evaluate_bot.py --two-street
PYTHONDONTWRITEBYTECODE=1 python3 pokerbots-starter/local_match.py bot.py \
  pokerbots-starter/bots/house/equity_bot.py pokerbots-starter/bots/house/aggro_bot.py \
  pokerbots-starter/bots/house/calling_station.py --hands 40 --seed 381030
```

Nine unit tests passed. In the starter-runner smoke test the current upload defaults earned +19,326 chips in 40 hands, with one rebuy, zero timeouts or errors, and a 6.9 ms maximum response. The opponent bots use randomness, so the single smoke result validates execution and gives a rough latency check. The house equity bot uses random-hand equity and one standard sizing, the aggro bot adds frequent raises, and the station checks or calls. [Starter runner](pokerbots-starter/local_match.py) · [House opponents](pokerbots-starter/bots/house)

### Paired starter-engine matches

Used the starter `BotProcess`, `Hand` and `play_hand` APIs to run 40-hand matches with seeds 381000–381007 and two opposite hero seats per seed. The HU opponent was the house station. The six-seat field was equity, aggro, station, equity, aggro, station with hero replacing one seat. For each mode, rotate the button from seat 0, initialize a persistent match RNG with `Random(seed)` and give each hand its own `Random(match_rng.getrandbits(64))`, start each seat at 10,000 and deduct every rebuy. Set bot parameters through `play_hand(parameters=…)`. For pairing, temporary copies of all bots seeded the standard RNG before each decision with the string representation of `(hand_number, me, hole, board, len(history))`. That wrapper changes stochastic sampling, so the smoke run separately exercised the original file directly. [Starter driver](pokerbots-starter/pokerbots/engine/driver.py) · [Starter runner](pokerbots-starter/local_match.py)

| Field | Default chips/40 | Reference chips/40 | Reference minus default, paired 95% half-width | Both switches added to reference |
|---|---:|---:|---:|---:|
| HU calling station | +7,515 | +3,922 | −3,593 ± 1,238 | 0 |
| Six-seat mixed | +15,745 | +16,730 | +985 ± 9,337 | 0 |

With geometric value and selective steal both enabled, final P&L and decision counts matched the reference across the paired matches. No turn raise above twice the pot was observed. Across both fields and all modes, 9,368 hero replies returned successfully and the longest took 12.6 ms. Reply success is a protocol measurement. For rule coercion, count the engine's `source` field in a subsequent instrumentation run. These results favor evaluating a simple value-heavy preset against callers and explain why a mixed-field reference win is still unresolved.

### Proxy ablation

Each six-seat row is a 12-seed block of 50-hand matches with two opposite hero seats per seed and paired deals. The lineup contains two default-equity bots, two threshold bots, one passive threshold bot and one calling station, with a seat replaced by hero. Threshold bots use a river call cutoff of 35% proxy equity through half-pot and 55% above it. The passive threshold bot checks and calls on earlier streets. Entries are chip P&L differences per 50 hands with approximate paired 95% half-widths. [Evaluator](evaluate_bot.py)

| Seed start | Current reference vs upload defaults | Current vs old reference | Calibrated preflop alone vs full reference |
|---:|---:|---:|---:|
| 347000 | +11,500 ± 4,887 | +1,207 ± 1,720 | −1,278 ± 1,705 |
| 357000 | +5,740 ± 5,575 | +953 ± 1,644 | −580 ± 1,282 |

The reference as a whole improved these proxy results. The incremental improvement over the old reference is uncertain in both blocks. The postflop-only ablation ended within 374 chips per match of the full reference in each block, with intervals that crossed zero. Repeat the ablation in the starter engine before crediting the individual changes. [Evaluator](evaluate_bot.py)

The separate two-street proxy runs used eight 50-hand seed pairs against each opposing family. Geometric value gained +285 ± 373 chips versus reference against the passive threshold opponent, with three geometric turn bets. Against the active threshold opponent it gained +139 ± 271, with two turn bets and one counted river bet. The evaluator counts later raises after the geometric flag is set, so action attribution needs explicit policy tags. Selective steal produced identical P&L to reference and logged zero observations and trials. [Bot](bot.py) · [Evaluator](evaluate_bot.py)

## Findings and implementation tasks

### 1. Repair blind defense at larger prices and bootstrap steals

The 1,326-combination big-blind sweep at 100 BB confirms that the new calibration corrected the previous minimum-open failure. It still folds 95.5% of holdings facing a six-blind open, and the defense rate falls sharply between three and six blinds. That large-price response calls for sharper validation against strong, loose and randomized opening ranges. A fold rate alone does not establish exploitability because opening sizes have different risk and because calls and reraises have continuation value. [Bot](bot.py) · [Evaluator](evaluate_bot.py)

| SB raise-to | Old reference folds | Calibrated reference folds |
|---:|---:|---:|
| 200 | 1,210/1,326 (91.3%) | 512/1,326 (38.6%) |
| 300 | 1,210/1,326 (91.3%) | 812/1,326 (61.2%) |
| 600 | 1,240/1,326 (93.5%) | 1,266/1,326 (95.5%) |
| 2,000 | 1,280/1,326 (96.5%) | 1,270/1,326 (95.8%) |

A separate small-blind sweep ran `get_action` on all 1,326 holdings in an unopened 150-chip pot with 100 BB and selective steals enabled. All 95 default baseline raises went to 230 and all 82 reference raises went to 250. The learner accepts baseline observations only at 200. With no observations its eight-observation gate prevents a trial. This explains the experiment's zero activations. [Bot](bot.py)

- Fit or tabulate BB call and reraise ranges across opener position, stack and price. Walk the price grid in smaller increments and compare to a defender that adapts its range to the opener. Evaluate the whole hand and track incremental investment.
- Add a clean source of training opportunities. First use public small-blind opens by other players in observed hands when the full sequence is available. For sparse estimates, test spending a fixed number of existing value-raise opportunities at the minimum size. Track those separately from weak-hand trials because hero's cards change the compatible BB range. Keep the prior and risk cap, and add an expiry or decay for observations. Test cold start, switch activation between hands, adaptation after a team starts reraising, and a 22-minute equivalent sample budget.
- Test incremental-risk price probes at multiple legal sizes. Compare a 2×, 3× and 6× open with a smooth response and a coarse defender on identical deals, including a pot-matched alternate size. For each size, report immediate folds, payoff after a call or reraise, and P&L in later hands. Use the fold rate only to screen candidates, then choose using the full continuation.

### 2. Reconstruct starter history before tuning ranges

In the starter engine, a raise record's `amount` is the street total and a call or blind posting is incremental. `pot_before` lives in a separate driver diagnostics map. The bot receives history without it, so the current street-weighted estimator substitutes the same 0.65 ratio for small bets and shoves. The proxy instead injects `pot_before` and uses incremental raise amounts. The engine also records coerced actions as `source: "coerced"` while this bot's learning rejects only a truthy `coerced` field. A substituted action can therefore enter opponent reads. [Starter table](pokerbots-starter/pokerbots/engine/table.py) · [Starter driver](pokerbots-starter/pokerbots/engine/driver.py) · [Bot](bot.py)

Reconstruct street contributions and cumulative pot from blind posts and history. Reset street contributions on each transition. For sizing likelihood, subtract the actor's previous contribution and distinguish the call component from the extra raise. Verify reconstruction against the driver's diagnostic map including reposts, short all-ins and reopens. Normalize `source` and any server `coerced` flag before learning. Remove the proxy-only history fields from production-shaped runs and attach diagnostics out of band. With real histories, compare size-blind action-time weights, size-aware weights, and a blocker-aware combo model.

A separate 160-deal heads-up river test with empty history compared `conditioned_equity` with exact enumeration of the 990 compatible holdings. Deals came from `Random(422000)` sampling seven cards per trial, first five board and last two hero. Mean absolute error was 3.64 percentage points, worst error was 11.66, and eight decisions were on opposite sides of the 62% raise threshold. Test exact river enumeration near a decision boundary and cache per-board ranks. Keep error from finite sampling distinct from error in the underlying range weights. [Bot](bot.py)

### 3. Recover value against callers

The reference gave up a substantial edge against the pure calling station. First ablate opening ranges, postflop raise thresholds, and bet size separately to locate the loss. On observed high-call teams compare the reference with a value-heavy preset using wider profitable preflop opens and larger value sizing when calls remain insensitive to price. Use a sticky-but-price-sensitive defender and a trap-and-raise defender as controls. Require evidence by team and effective stack before widening, and report value from calls separately from profit due to folds. [Bot](bot.py) · [House station](pokerbots-starter/bots/house/calling_station.py)

### 4. Put a price limit on geometric pressure

For a 200-chip limp pot at 100 BB with 9,900 effective remaining, `geometric_sizes` returns 2,400, 3,233 and 3,900 with one-chip increments, assuming the legal bounds permit them. The selector prefers 2,400, or 12× pot, since it is closest to 0.65× pot. At a 500-chip pot and 9,750 behind, the smallest generated arm is still 2,250, or 4.5×. The geometric flag also persists through a turn reraise, so it can affect the river after a materially different line. [Bot](bot.py)

- Generate both a standard turn action and a geometric arm. Set a maximum tested turn ratio and reject geometries where the resulting river target requires exceeding it. Compare conditional EV under plausible calls and raises, including worse hands lost to oversizing. Find useful trigger frequency by SPR bucket before testing blockers.
- Keep a plan with target team, actual turn price and intended river ratio. Invalidate it when the turn is reraised, the opponent changes, or the realized pot or effective stack drifts beyond tolerance. On the river compare check, value bet and shove with the realized price and updated calling range.
- Test a constrained off-grid variant where a near-standard turn bet leaves an unfamiliar river ratio. Compare standard sizing, capped geometry, and an equal-risk placebo. Use actual-price and grid-translating defenders, then a reduced river resolver that sees the exact bet and inherited ranges. Add blocker-driven semibluffs only after value and opportunity analysis. [Off-tree resolving research](https://papers.nips.cc/paper_files/paper/2017/hash/7fe1f8abaad094e0b5cb1b01d712f708-Abstract.html)

## Release criteria

Use the starter engine for paired six-seat tests with all seat rotations and fresh seeds, then replay short schedules with changing tables, 50-rebuy accounting and actual-equivalent hand counts. Report net chip P&L per round, strict firsts, tail loss and counts of opportunities, overrides, responses, later investment and valid decisions. Require the reference challenger to beat current upload defaults on a preregistered mixed field. Evaluate each exploit against that reference with a prespecified downside limit against smooth, adaptive and raise-heavy controls. Measure latency tails and invalid actions in the upload smoke test or official sandbox before changing live settings. [Competition rules](spec.md) · [Starter runner](pokerbots-starter/local_match.py)

## All-in strategy after the leaderboard snapshot

Rajiv led the supplied snapshot at +10,050, with second at +820 and no rebuys among the listed teams. A clean 10,000-chip double-up from breakeven would put us at +10,000, 50 chips behind the current leader. Dead money can cover that gap, while shorter opponents cap the gain and opponents can fold or improve their scores. Use this snapshot as a test scenario for a short round with a large early lead. [Competition scoring](spec.md)

**Test value shoves first.** Offer the effective all-in alongside a standard value bet when opponent calling behavior and equity against the calling range make the shove competitive. For a heads-up bet risking `B` into `P`, with fold probability `f` and expected pot share `e` when called, the incremental chip value is `f*P + (1-f)*(e*(P+2*B)-B)`. Compare it with smaller bets and checking. Treat opponent folds, calls, and effective stack as inputs. A full 10,000-chip loss costs 10,000 in net score even after the rebuy.

**Test a separate late-round mode for first place.** Use a manually selected live preset if the team knows its standing and the remaining time. The documented bot state supplies hand data, while the dashboard can apply settings at the next hand. Simulate trailing, leading, and within-one-double-up scenarios with few hands remaining. Compare the baseline, chip-EV value shoves, and a rank-aware variant that accepts a bounded chip-EV cost only when the tested probability of finishing first increases. Require a credible chance of being called by a beatable range and of overtaking the projected leader. Track round first-place probability, cumulative P&L across all three rounds, and downside. Keep rank-aware aggression opt-in and avoid using an early snapshot as a fixed target. [Bot API, live controls, and scoring](spec.md)

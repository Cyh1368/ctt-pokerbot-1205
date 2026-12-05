# Research proposal for CQG PokerBots

Keep `river_policy="off"` as the upload default. Build a position- and action-aware baseline, then test targeted river deviations against opponents with measurable sizing or range errors. The leaderboard objective is cumulative chip P&L after buy-ins across three 22-minute rounds. Table first-place rate and rebuy counts are diagnostics. The field is up to six-handed with periodic reseating and a one-second decision budget. [Competition rules](spec.md)

A true two-player zero-sum equilibrium protects its game value against arbitrary deviations. The competition is multiplayer and the proposed targets are implementation errors in approximate bots, such as mapping unseen bets to a fixed grid or using a static range after an unusual line. Off-tree resolving is a useful hard control because published heads-up experiments found it stronger than action translation. The prevalence of either response in the tournament field is unknown. [Libratus subgame-solving paper](https://papers.nips.cc/paper_files/paper/2017/hash/7fe1f8abaad094e0b5cb1b01d712f708-Abstract.html) · [Pluribus paper](https://doi.org/10.1126/science.aay2400)

## Experiments on the current working copy

Ran with Python 3.14.7. The tested `bot.py` SHA-256 was `0f64fa1211246d3e5f0d68a99325a9258df5ac2a634accf7681285c2415c5daa`. The five evaluator unit tests passed. The official starter package and match runner were absent locally. All match results below use the repository evaluator, which substitutes 32 deterministic samples for the server equity helper, omits timed play and reseating, and uses simplified raise legality. Its opponents are heuristics. [Bot](bot.py) · [Evaluator](evaluate_bot.py) · [Competition rules](spec.md)

```sh
PYTHONDONTWRITEBYTECODE=1 python3 evaluate_bot.py --test
PYTHONDONTWRITEBYTECODE=1 python3 experiment.py
PYTHONDONTWRITEBYTECODE=1 python3 -u evaluate_bot.py
PYTHONDONTWRITEBYTECODE=1 python3 -u evaluate_bot.py --holdout
```

### Synthetic river decisions

The bot's current `choose_size` scored each arm set on the same 120 sequences of 160 decisions per defender family, with a 100-chip pot and perfect knowledge of pure value versus pure bluff. These scores are chips per decision above checking. The uncertainty is an approximate paired 95% half-width over sequences. The standalone tuning experiment also selected the adjacent-arm, no-exploration configuration and estimated a gain of 2.20 ± 0.46 over its three-size ablation across all six families. [Experiment](experiment.py) · [Evaluator](evaluate_bot.py)

| Defender | 3 standard sizes | 5 boundary sizes | 5 interior-control sizes | Boundary minus interior |
|---|---:|---:|---:|---:|
| Hard threshold | 33.55 | 39.33 | 32.94 | +6.39 ± 2.05 |
| Smooth | 27.48 | 28.64 | 28.03 | +0.61 ± 0.45 |
| Sticky | 42.27 | 43.06 | 41.72 | +1.34 ± 0.36 |
| Rounded | 27.26 | 27.95 | 27.02 | +0.93 ± 0.41 |
| Shifting threshold | 33.34 | 36.83 | 32.60 | +4.23 ± 1.32 |
| Curved | 27.98 | 29.28 | 27.51 | +1.77 ± 0.42 |

The five-arm control tops out at 100 chips and the boundary grid reaches 101. Its positive results on smooth and sticky defenders can reflect ordinary sizing or learning differences. Isolate the discontinuity by matching maximum risk and arm count, comparing the immediate legal size below and above a defender's configured cutoff, and relocating that cutoff between defender instances. The synthetic learner pools observations across the two hand classes. The actual boundary policy keys its reads by opponent, absolute pot, hand class and full turn line, so its learning opportunities are much sparser. [Experiment](experiment.py) · [Bot](bot.py)

### Paired match results

Each row uses 12 seeds, two hero seats per seed, identical deals across policies, and 50 hands per match. Overlays use scaling. Values are chip P&L differences per 50 hands versus the default policy with approximate paired 95% half-widths across seeds. `range_standard` uses 0.5×, 0.75× and 1× pot. `range` adds boundary neighbors, and `range_value` restricts the standard grid to hands with at least 60% modeled showdown share. [Evaluator](evaluate_bot.py) · [Bot](bot.py)

| Match field | Default chips/50 | Range standard Δ | Range boundary Δ | Range value Δ |
|---|---:|---:|---:|---:|
| HU current baseline | 0 | −192 ± 1,655 | −188 ± 1,661 | +975 ± 1,231 |
| HU threshold | 2,058 | +337 ± 1,242 | +409 ± 1,240 | −12 ± 1,047 |
| HU passive threshold | 4,164 | +475 ± 259 | +605 ± 254 | +374 ± 240 |
| HU calling station | 7,782 | +338 ± 474 | +190 ± 457 | +609 ± 468 |
| Six-seat mixed, original seeds | 7,394 | +12 ± 23 | +12 ± 23 | +12 ± 23 |
| Six-seat mixed, holdout | 6,719 | 0 | 0 | 0 |
| HU calling station, holdout | 8,668 | −50 ± 390 | −94 ± 386 | +160 ± 372 |

The passive-threshold gains apply to both sizing grids. The table's intervals measure performance versus the default and cannot establish the effect of the boundary neighbors versus the standard grid. On the original mixed seeds each overlay bet twice in 2,278 hero decisions and all policies took a strict first in 6 of 24 appearances. In the mixed holdout each tested overlay made four bets across 2,328 hero decisions and produced identical outcomes to the default on all paired runs. Four bets are too few to estimate a field-wide edge. The default and all three overlays took a strict first in 5 of 24 holdout appearances. Local timing uses the lightweight helper and cannot establish compliance with the official CPU budget. [Evaluator](evaluate_bot.py)

### Wider value-bet probe

Ran a fresh paired test with seeds 122500–122507, 50 hands, and two opposite hero seats per seed. Compared the current default, scaled `boundary`, scaled `range_value`, and a temporary `range_value` variant adding legal 0.25×, 1.5× and 2× pot sizes. To reproduce, patch `evaluate_bot.bot.river_sizes` only for the wide hero's decisions, append `round(fraction * pot / increment) * increment` to its standard grid, then deduplicate and filter to the legal bounds. Generate deals with `random.Random(seed).sample(bot.DECK, seats*2+5)` once per hand. Use hero seats `seed_index % seats` and `(seed_index + seats//2) % seats`, with all other policies set to `off`. Use `evaluate_bot.play` and average paired hero P&L across the two seats before calculating the interval over seeds. [Evaluator](evaluate_bot.py)

| Match field | Boundary Δ vs default | Value Δ vs default | Wide value Δ vs default | Wide minus standard value |
|---|---:|---:|---:|---:|
| Six-seat mixed | 0 | −123 ± 242 | −123 ± 242 | 0 |
| HU calling station | +90 ± 177 | +617 ± 574 | +2,260 ± 1,312 | +1,643 ± 918 |

Both value policies placed 80 overlay bets against the calling station and one in the mixed field. The pure boundary policy placed two and zero, respectively. Prioritize testing wide value against opponents who demonstrably overcall, and ablate the small bet and overbets individually. The station experiment shows a sizing opportunity against an always-call rule. It provides no evidence about how often that rule occurs in competition.

## Implementation order

1. **Build a stronger reference policy.** Freeze today's bot for comparisons. Add position- and effective-stack-aware preflop ranges for unopened pots and versus opens, calls and reraises. Keep heads-up and multiway postflop cases distinct. Replace uniformly random opponent holdings with compact range weights updated by position, bet size, street and aggression. Start with table-driven weights and validate each street independently. The current baseline uses a single random-hand equity threshold for raising at each opponent count and largely ignores the betting line. A stronger reference also provides useful fallback actions when opponent evidence is sparse. [Bot](bot.py)
2. **Fix river state and candidate accounting.** The overlay requires a 100-chip pot unless scaling is enabled. Ordinary heads-up contested rivers have at least 200 chips at 50/100 blinds, and a 100-chip minimum open removes half-pot-minus candidates even at some legal pots. Honor the actual legal raise-to bounds and chip increment, using the risked increment for EV. Preserve the exact integer side of each targeted threshold in the statistics key. For example, at a 4,000-chip pot, ratios for 2,000 and 2,001 both round to 0.500 in today's range modes. Unit-test odd pots, short stacks, deduplication, effective all-ins and calls after raises. [Bot](bot.py) · [Competition rules](spec.md)
3. **Compare bet EV to showdown EV on every candidate.** Track fold, call and raise probabilities separately with showdown shares conditioned on each branch and on blockers. For a called heads-up bet of `B` into `P` with expected showdown share `s`, the chip value from this decision is `s*(P+2*B)-B`. Compare the full branch-weighted EV to `P*s_check`. In the raise branch compute the value of the continuation using the actual call price or a conservative range of raise sizes. Fix the current automatic fold after a raise for every hand short of a strict winner. A hand guaranteed at least a chop should call when the guaranteed share covers the price. Test raised pots with a bluff-raiser and include board-play ties. [Bot](bot.py) · [Competition rules](spec.md)
4. **Pool sparse reads and quantify uncertainty.** Accumulate eligible public sizing responses throughout played hands. Back off from coarse team-and-line contexts to team and population priors, and age observations when a team's response shifts. Use shown hole cards to validate range weights conditional on reaching showdown. Folds and unshown holdings provide censored labels. Use only observed responses to the actual wager. Publish opportunity counts, posterior sample sizes and EV confidence for every exploit. Track team IDs across reseats and clear round-specific state appropriately. [Bot](bot.py) · [Competition rules](spec.md)

## Out-of-distribution candidates

| Candidate | Target behavior and action | Control and falsification |
|---|---|---|
| Cross a measured sizing boundary | In position after a heads-up river check, compare the last legal bet at or below and the first legal bet above 0.5× or 1× pot. Select the crossing only when estimated incremental EV clears uncertainty and the fallback. Use the cheaper side with a bluff if it induces the same folds. For a pure bluff that folds to raises, the break-even fold fraction versus checking is `B/(P+B)`. | Hidden and shifted thresholds, interior placebo with equal arm count and risk ceiling, smooth exact-price defender, and randomized translation. Require the advantage to follow the actual threshold. |
| Polar overbet after a weak turn line | On runouts that favor hero's range after the opponent checks or passively calls, offer 1.25×, 1.5× and 2× pot when legal. Candidate bluffs block likely calls or raises and leave likely folds available. Use strong value and price-aware raise continuations. Estimate cappedness from the prior actions and board. | Compare to standard sizing, widened value-only sizing, and the same wide grid without blockers. Include traps and bluff raises. Require value-only against sticky defenders to outperform forcing bluffs. |
| Small value bet against a wide check range | Offer 0.25× or 0.33× pot when legal against defenders who call small with a wide range and fold worse hands at normal sizes. Model opponents who raise small bets aggressively. | Compare against check and 0.5× with matching value range, and test with a raise-aware opponent. |
| Delayed aggression | Trial a flop or turn check with selected strong hands, then bet a favorable river after two passive actions. Hypothesis is that a static line model overweights weak showdown hands after delayed aggression. Re-estimate the river range using both players' earlier actions. | Compare the entire hand against standard earlier-street aggression, including missed streets of value and equity given away. Test only after the river model passes its controls. |

Start with zero forced probes. Evaluate a separate cheap-probe treatment only if the data show too few sizing comparisons. Set a per-round chip budget, log action probabilities and keep probes in eligible heads-up spots with small estimated opportunity cost. Make each candidate independently selectable and default its live switch off.

## Evaluation and release gate

- **Reproduce and instrument.** Replay the same deals and seat assignments for baseline and candidates, then rotate all six seats on fresh seed blocks. Log actual minimum and maximum, effective stack, sizes discarded, eligibility, chosen arm, response, showdown, increment versus check when identifiable, coercion, decision latency, rebuy count and total P&L. Treat the seed block or independently simulated round as the unit of inference.
- **Use a preregistered opponent mix.** Include equity heuristics, calling stations, hard and randomized translators, smooth true-price defenders, traps and adaptive bluff-raisers. Add a reduced heads-up river solver with explicit legal off-grid responses to measure how the strategy fares when the defender can adjust. Optimize on one seed and opponent split and lock policy parameters before evaluating new seeds, threshold locations and defender implementations. Report per-family and mixed-table results with equal-weight seed blocks and paired intervals.
- **Simulate the event.** Use the official runner when available and verify its history/result schema, legal actions, short all-ins, side pots and 50-rebuy accounting. Where fixed-hand tests are used, also run short, reseated schedules that stress cold-start learning. Measure decision and callback tails in the official resource limits. Require zero invalid actions or timeouts in the validation suite, target p99 below 200 ms with worst observed decision below 750 ms, and verify the single-file 200 KB upload.
- **Promote only with held-out evidence.** Require the paired 95% lower bound on mixed six-seat P&L improvement to exceed zero against the stronger reference. Prespecify a tolerable downside for smooth, resolving and adaptive defenders before testing. Report tail losses and first-place frequency alongside cumulative P&L. Keep the strongest validated preset available through the existing live controls for between-hand changes. [Competition rules](spec.md)

## Reference-policy and threshold follow-up

The optional `reference_policy` preset adds position, prior raises, call price and effective stack to preflop decisions. It samples disjoint opponent holdings postflop, weighting them using each opponent's public aggression and calls. Heads-up and multiway value and call thresholds differ. Disabling the preset retains the original reference for paired comparisons. The upload defaults keep the preset and river overlay disabled.

Run `python3 -B evaluate_bot.py --reference` to reproduce the six-seat comparisons. Each seed block contains 12 independent deals schedules with two opposite hero seats and 50 hands per match. The fixed field includes equity heuristics, threshold defenders, a passive threshold defender and a calling station. The estimates are paired differences over seeds, with approximate 95% half-widths.

| Seed block | Original chips/50 | Reference chips/50 | Paired improvement | Strict firsts, original → reference |
|---|---:|---:|---:|---:|
| 156000–156011 | 5,093 | 13,283 | +8,190 ± 3,925 | 3/24 → 9/24 |
| 166000–166011 | 5,646 | 8,529 | +2,883 ± 3,888 | 4/24 → 6/24 |

The fresh batch's lower bound is below zero. Keep the preset available for further validation. The maximum reference decision time was 6.3 ms in the proxy. Measure official runtime separately.

Run `python3 -B evaluate_bot.py --boundaries` for the matched-risk synthetic control. Both grids have two arms and the same maximum wager. The adjacent grid compares the cutoff to one chip above it. The placebo moves the cheaper arm eight chips below the cutoff. With a 25-point fold jump, adjacency gained 0.53 to 1.96 chips per decision across five cutoff locations. With a smooth response, results ranged from −0.03 to +0.54. The smooth-placebo gains show that moving the lower arm changes ordinary sizing value too. This experiment still assumes known pure hand classes and leaves exact-price, randomized and resolving defenders for a later match suite.

River range modes now keep exact fractions for sizing reads and track observed raises separately from calls. The continuation calls with holdings that are guaranteed at least a chop and folds other hands to raises unless they are unbeatable. The raise likelihood and range weights remain heuristic. Estimating mixed-hand call EV from actual raise prices, pooling sparse reads, and running the official event and resource checks remain open.

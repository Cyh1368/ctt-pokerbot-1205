# Research proposal 2 for CQG PokerBots

Fix the new reference policy's blind defense before promoting it to the upload default. Its six-seat results justify another iteration, and an exhaustive probe exposes a low-cost way to exploit its current big-blind range. The first candidate to validate is a selective minimum open with an explicit continuation plan against teams that fold too often. The next is a stack-aware two-street line against defenders that translate unfamiliar bet sizes or rebuild ranges from the current street alone. [Bot](bot.py) · [Competition rules](spec.md)

The experiments target weaknesses in approximations. In balanced two-player zero-sum play, an exact equilibrium protects its game value. Action translation can lose value against unfamiliar sizes, and off-tree resolving is a stronger test of a sizing exploit. The competition field and its solver usage are unknown. [Brown and Sandholm on off-tree solving](https://papers.nips.cc/paper_files/paper/2017/hash/7fe1f8abaad094e0b5cb1b01d712f708-Abstract.html) · [Brown and Sandholm on multiplayer poker](https://doi.org/10.1126/science.aay2400)

## Snapshot and measurement

Tested working-copy `bot.py` SHA-256 `b2deb52b3caf13a62b98bf448560d9f49bdd7528b7d336b011b3951845e2aa5a` with evaluator SHA-256 `879585fc6062cebb4fa7576c3af91adc9138d47df2f86b4b3192b84d0c2486d8`. The updated bot has an optional position-aware preflop and action-weighted postflop reference, exact rational sizing keys, and a continuation for a guaranteed split. Upload defaults still select the original baseline. The official starter package was absent. The proxy uses 32 deterministic equity samples for the original policy, simplified raise legality, fixed 50-hand episodes and static lineups. All uncertainty below is an approximate paired 95% half-width across independent seeds, or individual deals for the reset-stack test. [Bot](bot.py) · [Evaluator](evaluate_bot.py)

```sh
python3 -B evaluate_bot.py --test
python3 -B evaluate_bot.py --boundaries
python3 -B -u evaluate_bot.py --reference
```

Six unit tests passed. The built-in six-seat benchmark uses the lineup baseline, threshold, passive threshold, calling station, baseline, threshold, with one seat replaced by hero. It replays 12 seeds per block with two opposite hero seats per seed. A threshold defender calls on the river at 35% proxy equity below or at half pot and 55% above it. The passive variant checks or calls on earlier streets, and the station calls any legal wager. [Evaluator](evaluate_bot.py)

| Seed block | Default chips/50 | Reference chips/50 | Paired change | Strict firsts, default to reference |
|---|---:|---:|---:|---:|
| 156000–156011 | 5,093 | 13,283 | +8,190 ± 3,925 | 3 to 9 of 24 |
| 166000–166011 | 5,646 | 8,529 | +2,883 ± 3,888 | 4 to 6 of 24 |

The second block's interval crosses zero. Worst reference decision time in these runs was 6.45 ms on the local proxy. Timing needs official sandbox validation. The synthetic equal-arm-count, equal-ceiling test gave the immediate-neighbor grid +1.04 ± 0.76 chips per spot at a half-pot boundary with a 25-point fold jump and −0.03 ± 0.15 with a smooth response. At a pot-sized boundary with a jump it gave +0.66 ± 0.82. Both grids could cross the threshold, so this measures the value of a nearby cheaper alternative when compared with a cheaper size eight chips below the threshold. The synthetic evaluator supplies the location of the cutoff. Treat cutoff discovery as a separate test. [Evaluator](evaluate_bot.py)

## New experiment 1. Attack the preflop price response

Enumerate every legal BB hole pair in a heads-up hand facing the SB/button's first raise. Start with 10,000 chips and 50/100 blinds. Set BB's posted bet to 100, pot to `100 + target`, call price to `target - 100`, min reraise to `2*target - 100`, and max to 10,000. Call the actual `MyBot.get_action` with one preflop raise in history. Compare `reference_policy` on and off using the same combinations. [Bot](bot.py) · [Evaluator](evaluate_bot.py)

| SB raise-to | Default BB folds, 1,326 combos | Reference BB folds, 1,326 combos |
|---:|---:|---:|
| 200 | 138 (10.4%) | 1,210 (91.3%) |
| 300 | 356 (26.8%) | 1,210 (91.3%) |
| 600 | 643 (48.5%) | 1,240 (93.5%) |
| 2,000 | 879 (66.3%) | 1,280 (96.5%) |

With the opener holding 7♣2♦, the reference folds 1,112 of 1,225 compatible combos to 200. The default folds 122 of 1,225. Relative to folding the small blind, a minimum open risks 150 to win the 150 already posted. If hero checks when free and folds to every subsequent paid action, the conservative single-hand payoff floor is `150*(2*p_fold-1)`, or +122.3 versus the reference and −120.1 versus default. The negative floor leaves room for showdown and continuation value. The reference uses a fixed raise-count penalty and a price adjustment that starts above two blinds to call, which is why the 200- and 300-chip opens elicit identical decisions. [Bot](bot.py)

### Match and reset-stack tests

The trigger replaced a default fold with a minimum open only on the unopened heads-up button when `starting_score <= 11` and raising was legal. In the normal variant the bot used its default policy for the rest of the hand. The capped variant checked for free or folded to a wager for the rest of the trial hand, including any preflop reraise. The tight defender used the current reference policy only when defending the BB preflop and default behavior everywhere else. The other defender used the default throughout. [Bot](bot.py) · [Evaluator](evaluate_bot.py)

| Defender | Immediate folds per trial open | Normal continuation Δ chips/50 | Capped continuation Δ chips/50 |
|---|---:|---:|---:|
| Tight reference BB | 88/98 | −678 ± 1,735 | −896 ± 1,600 |
| Default BB | 13/101 | +609 ± 1,618 | +44 ± 721 |

For the match rows, use seeds 297000–297019, each creating 50 deals via `Random(seed).sample(bot.DECK, 9)`, both hero seats per seed, fresh player instances and `off` evaluator settings for both seats. Override only the described decisions and record a fold when the two-action history ends with the villain folding. Compute each seed's paired difference from the average of both seats and use `evaluate_bot.interval`. For the reset-stack control, draw 1,200 deals from one `Random(308000)`, run them as separate one-hand matches with hero in seat 0 and both stacks at 10,000, then replay eligible hands under the default. [Evaluator](evaluate_bot.py)

| Reset-stack defender | Immediate folds per trial open | Capped continuation Δ chips per eligible hand |
|---|---:|---:|
| Tight reference BB | 99/110 | +123.6 ± 16.3 |
| Default BB | 10/110 | −13.6 ± 33.1 |

The reset-stack result confirms the local price exploit. The 50-hand results leave the overall P&L effect uncertain, even with capped continuation. Opening changes accumulated stacks, which can change legal bets and subsequent results. The next run should attribute P&L on trigger hands and later hands separately and scale the seed count before changing live defaults. Keep the heads-up fixture as a regression test for the defense repair.

## New experiment 2. Cheap out-of-position lead and nut trap

Ran fresh paired matches with seeds 284000–284015, 50 hands, and hero seats `index % seats` and `(index + seats//2) % seats`. All actions went through the current bot and the evaluator's legality checks. Both treatments override the default only on heads-up rivers with hero acting first. The lead bets the minimum when proxy equity is at most 15% and the minimum is at most a third of the pot. The trap checks a strict unbeatable hand passing a 95% equity prescreen, then raises if facing a single opening bet and raising is legal. Its legal target is the opening bet plus 75% of the pot after calling. The optional reference is an additional comparison. [Bot](bot.py) · [Evaluator](evaluate_bot.py)

The experimental defenders use the default bot before heads-up rivers. On those rivers, the translator calls against the 35%/55% hard cutoff. The smooth defender uses the actual incremental call price divided by the pot after calling, plus four percentage points, as its equity cutoff. Both open 65% pot with at least 78% proxy equity when free. The auto-stabber uses the translator calling rule and opens 65% pot whenever raising is legal. The six-seat field was baseline, translator, smooth, auto-stabber, station, smooth. Generate deals with `Random(seed).sample(bot.DECK, 2*seats+5)`. Use `play` and average the two seats within each seed before computing the interval. [Evaluator](evaluate_bot.py)

| Field | Lead change | Trap change | Reference change | Lead bets / trap checks |
|---|---:|---:|---:|---:|
| HU translator | −359 ± 617 | 0 | +7,382 ± 3,960 | 10 / 0 |
| HU smooth | −47 ± 73 | 0 | +6,955 ± 3,405 | 10 / 0 |
| HU auto-stabber | −47 ± 73 | 0 | +4,789 ± 4,199 | 10 / 0 |
| Six-seat mixed | 0 | −14 ± 27 | +3,225 ± 5,239 | 0 / 1 |

The lead had no observed benefit. The trap never reached a check-raise, so these results primarily measure opportunity frequency. Before spending more on traps, use opportunity sampling with legal generated river states or condition the fixture on a genuine trap hand and a betting opponent. Report that conditional estimate alongside natural match frequency. Folded cards or the deal generator's private state belong only in evaluation.

## Implementation brief

1. **Calibrate the reference before adding deviations.** Build blind-defense buckets by position, actual incremental price, effective stack, open size and action behind. Use combo-weighted charts or calibrated ranges with explicit SB vs BB coverage. Add a benchmark that sweeps open prices and verifies sensible aggregate fold/call/raise rates. Ablate the updated preflop and postflop policies separately across all six seats. Correct postflop likelihoods to use the actor, size and board visible when each action happened. Today's range weighting can assign a river-completed draw credit for earlier aggression, and its river turn filter treats folded players' actions as if the surviving opponent made them. Validate blockers and multiway mixtures. [Bot](bot.py)
2. **Test a cheap, team-specific steal.** Begin with an unopened heads-up SB or six-seat SB once everyone else has folded. Add the button only after estimating the joint chance both blinds fold. Learn from observable opportunities using stable team IDs, position, effective stack and size. Shrink estimates toward a population prior and require a conservative fold-probability estimate above `B/(P+B)` plus a predeclared margin, where `B` is the incremental risk and `P` the existing pot. Cap the number and cost of low-confidence deviations in each round. Keep a continuation plan tied to the actual price and equity against the narrowed response range. Validate versus wide, tight, and adaptive BB defenders, including a defender that responds by 3-betting more often. [Bot](bot.py) · [Competition rules](spec.md)
3. **Test geometric turn pressure against static ranges.** In position, heads-up, facing a check after a passive line, generate ordinary turn bets plus a legal size that leaves a candidate river shove. With pot `P`, effective remaining stack `S`, and target river size `r` times the after-call pot, the turn bet is `(S-r*P)/(1+2*r)` before legal rounding. Offer `r` in 0.75, 1.0 and 1.5 when feasible. Use strong value alongside selected draws that remove likely strong calls and can improve. Recompute on the actual river and allow checking rather than committing to a shove regardless of runout. Compare standard sizing, geometric value-only, blocker-based semibluffs, and a legal same-risk interior placebo. Record opponent folds, raises, continuation range quality, and total hand P&L. Test against a hard translator, a smooth exact-price responder, and a small off-tree resolver that sees the actual bet and recognizes the inherited range. [Competition rules](spec.md) · [Off-tree solving paper](https://papers.nips.cc/paper_files/paper/2017/hash/7fe1f8abaad094e0b5cb1b01d712f708-Abstract.html)
4. **Use pooled, exact boundary labels.** Maintain raw chip size and pot for replay, but pool arm identity by designated threshold and side, such as `2*bet > pot`. With exact `Fraction` keys, 201/400 and 301/600 both represent the first legal chip above half pot and still get different records. Share evidence across pot sizes and coarse line buckets with team-specific shrinkage. Search for threshold location on training opponents and hold out unseen thresholds. Keep the existing raise response counts and extend the continuation model to plausible check-raises and raise sizes. [Bot](bot.py)
5. **Release only after a competition-shaped holdout.** Log opening opportunities, chosen size, immediate response, later investment, total hand P&L and action time. Replay paired seeds across all six seats, vary opponent mixtures and reshuffle lineups. Compare full, time-limited round P&L net of rebuys, using the official runner and the stronger reference as soon as available. Set a paired lower-bound improvement goal on a preregistered mixed field and a downside tolerance for exact-price and adapting defenders. Keep independent live switches for each policy. Validate short all-ins, side pots, coerced responses, hardware budget and the single-file upload. [Competition rules](spec.md)

## Implementation and fresh local results

The reference now calibrates big-blind defense against a single open using incremental price, pot odds, remaining action and effective stack. Separate live controls isolate the preflop and postflop changes. Postflop weighting uses the actor and the board visible on each street. It uses a price ratio when the action supplies both an amount and a pre-action pot, and a fixed prior otherwise. River turn reads use the surviving opponent's actions. Range modes pool designated half-pot and pot arms across absolute pot sizes while preserving the integer side of each threshold.

Run `python3 -B evaluate_bot.py --blind-defense` for the exhaustive sweep and two mixed six-seat blocks.

| Open to | Old fold / call / raise | Calibrated fold / call / raise |
|---:|---:|---:|
| 200 | 1210 / 66 / 50 | 512 / 720 / 94 |
| 300 | 1210 / 66 / 50 | 812 / 420 / 94 |
| 600 | 1240 / 46 / 40 | 1266 / 30 / 30 |
| 2000 | 1280 / 22 / 24 | 1270 / 32 / 24 |

The six-seat blocks replay 12 independent seeds with two opposite hero seats per seed, rotating through all six seats. Figures show paired chips per 50 hands versus the original upload default, with approximate 95% half-widths.

| Seed block | Old reference | Preflop repair only | Street weighting only | Both repairs |
|---|---:|---:|---:|---:|
| 347000–347011 | +10,293 ± 4,575 | +10,222 ± 4,578 | +11,571 ± 4,879 | +11,500 ± 4,887 |
| 357000–357011 | +4,786 ± 4,748 | +5,160 ± 4,697 | +5,366 ± 5,580 | +5,740 ± 5,575 |

The repaired reference had 11 strict firsts out of 24 appearances in each block. The old reference had 12 and 11. The table's intervals are versus the upload default, so they do not establish improvement over the old reference. Peak local decision latency was 11.3 ms.

Run `python3 -B evaluate_bot.py --two-street` for two heads-up probes. The value-only geometric switch generated three turn bets against the passive threshold defender and two turn bets plus one river bet against the threshold defender. The paired increments versus the repaired reference were +285 ± 373 and +139 ± 271 chips per 50 hands, respectively. The conservative steal switch recorded no qualifying minimum opens or trials in these matches. It learns only from actual minimum-open responses, requires team-specific evidence to deploy, and caps additional initial wager risk at 15 big blinds per round. That cold start needs a longer or deliberately seeded validation before it can be judged on match P&L.

The reference and both deviations remain opt-in. Blocker semibluffs, the geometric placebo and adaptive or resolving controls, full round P&L with reseats, and official sandbox validation remain open.

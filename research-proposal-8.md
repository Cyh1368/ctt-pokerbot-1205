# Research proposal 8 · Aggression for a top-six finish

Build an aggressive policy that opens more profitable pots, gets paid by weaker hands, and takes larger covered swings when they improve the chance of qualifying. The objective is **the probability of finishing in the top six on net P&L after 40 minutes in a field of 110+ leaderboard entries**. The Day 2 Pineapple loss points to a specific change. Replace the temporary check/fold policy with ordinary value betting and the Pineapple prize overlay disabled, then repair how the bot prices deep raises. The prize logic still uses a fixed +22,350-chip target inherited from a top-three objective. Use six-seat games to isolate improvements and full-field tournaments to decide which policy to deploy. [Day 2 export](pokerbots-data-3/variants.csv) · [Working copy](bot.py#L672) · [Prize forecast](bot.py#L337) · [Competition format](day2-newvariants-spec.md#L7)

## Six-seat performance before the Pineapple check/fold change

The first benchmark uses the `bot.py` snapshot supplied at the start of the study, SHA-256 `4aa51bee4bd9900a2f65150b0050557ea781e1a90a6f0442dc640445eb18965b`. Each format and lineup uses 12 seeded 42-hand matches with six seats, rotating hero seats, fixed opponent IDs, 50/100 blinds, 10,000 starting stacks and up to 50 rebuys per bot. The starter `Hand` implementation deals, enforces betting rules, and settles pots. The bot uses its own equity paths and default decision settings with logging disabled. Dealer’s choice shuffles the variant order and plays six hands per variant, with a complete five-variant cycle before repeating. These short fixed tables estimate performance against the specified opponents. A 40-minute field estimate additionally needs reseating, the competition clock and the scores of every entrant. [Hand requests](pokerbots-starter/pokerbots/engine/table.py#L157) · [Settlement](pokerbots-starter/pokerbots/engine/table.py#L414) · [Variant definitions](pokerbots-starter/pokerbots/engine/variants.py#L51)

The lineups contain five copies of the named opponent or, for the mixed table, one each of calling station, house aggro, house equity, custom tight value and custom wide jam. The random bot samples a legal action. The mirror uses the same current defaults. The mixed-table comparisons pair the same seeds and hero seats with `shove_policy=off` or `prize_risk=10_bb`. The first removes prize and setup overlays. The second retains both and caps estimated chip-EV sacrifice for the prize decision at 10 big blinds (BB). [House opponents](pokerbots-starter/bots/house) · [Overlay selection](bot.py#L672) · [Prize risk cap](bot.py#L1030)

The 41 default cells contribute 20,664 hands and the paired controls contribute another 6,048. The mean intervals are exploratory and use 12 match-level observations per cell. The mixed-table threshold columns count finishes out of 12 at or above the listed net score. Firsts require strictly more net chips than all five table opponents. VPIP means voluntarily put chips in preflop and PFR means preflop raise frequency. Rebuys are totals across the 12 matches in the row. [Benchmark runner](#reproduce-the-six-seat-benchmark)

**Initial default mean BB/100 ± approximate 95% t interval**

| Variant | Station | Random | Aggro | Equity | Tight value | Wide jam | Mirror | Mixed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| NLHE | +433 ± 404 | +134 ± 230 | +473 ± 588 | -75 ± 205 | -65 ± 133 | -108 ± 316 | +28 ± 107 | +116 ± 358 |
| PLO | +1,159 ± 527 | +189 ± 141 | +393 ± 330 | +739 ± 542 | +97 ± 164 | +101 ± 107 | +29 ± 274 | +430 ± 360 |
| Red River | +1,679 ± 681 | +143 ± 271 | +193 ± 434 | +150 ± 371 | +10 ± 324 | +191 ± 181 | -54 ± 265 | +461 ± 385 |
| Short Deck | +474 ± 307 | +94 ± 170 | +137 ± 288 | -106 ± 322 | +44 ± 244 | +146 ± 278 | -170 ± 226 | +240 ± 191 |
| Crazy Pineapple | +1,480 ± 913 | +221 ± 217 | +493 ± 374 | +688 ± 552 | +261 ± 256 | +199 ± 192 | +81 ± 237 | +496 ± 285 |
| Dealer’s Choice | n/a | n/a | n/a | n/a | n/a | n/a | n/a | +441 ± 679 |

**Mixed-lineup score, aggression and downside over 42 hands**

| Variant | Median net | ≥+10k | ≥+30k | 1st | VPIP / PFR | Rebuys | Worst hand | Peak CPU ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| NLHE | -1,028 | 4 | 2 | 0 | 9.3% / 1.6% | 7 | -18,620 | 19.0 |
| PLO | +15,994 | 7 | 3 | 1 | 19.8% / 8.9% | 5 | -15,202 | 282.4 |
| Red River | +20,554 | 8 | 3 | 1 | 19.6% / 11.9% | 6 | -35,856 | 25.8 |
| Short Deck | +8,069 | 6 | 1 | 0 | 16.7% / 8.5% | 3 | -11,899 | 20.1 |
| Crazy Pineapple | +18,768 | 8 | 3 | 0 | 16.1% / 7.1% | 3 | -63,234 | 73.5 |
| Dealer’s Choice | +9,440 | 6 | 3 | 1 | 15.5% / 7.9% | 9 | -28,050 | 259.7 |

**Paired change from default on the mixed lineup**

| Variant | Prize and setup off | 10 BB EV cap | Seeds with changed net, off / cap |
| --- | ---: | ---: | ---: |
| NLHE | -4.8 ± 103.0 | +0.0 ± 0.0 | 7 / 0 |
| PLO | +0.0 ± 0.0 | +0.0 ± 0.0 | 0 / 0 |
| Red River | -253.8 ± 270.9 | +0.0 ± 0.0 | 6 / 0 |
| Short Deck | -183.5 ± 144.4 | +0.0 ± 0.0 | 9 / 0 |
| Crazy Pineapple | +50.0 ± 295.3 | +0.0 ± 0.0 | 6 / 0 |
| Dealer’s Choice | -131.3 ± 216.2 | +0.0 ± 0.0 | 4 / 0 |

**Value drove the clearest gains.** Against five stations, the default had positive mean BB/100 in all five formats, with 10/12 table firsts in Red River and 9/12 in PLO. PLO and Crazy Pineapple also posted positive results against house aggro and equity. House equity was harder in the other formats. The Short Deck equity-bot cell recorded 18 rebuys and a worst hand of −51,165. Tight-value and mirror results were generally less decisive. This favors opponent-specific sizing over a single aggression level.

**Mixed NLHE is the first opening experiment.** It opened or reraised preflop on 1.6% of hands, finished with a median loss of 1,028 chips and placed first in none of its 12 tables. The four other fixed formats had positive mixed-table means. The default placed first in none of the 60 five-jammer matches, despite positive mean results in some variants. Against that lineup its VPIP ranged from 3.6% to 6.3%. Test priced calls and premium value reraises against a separately modeled jam range. Mixed Pineapple also illustrates the downside of putting acquired depth at risk. Its largest single-hand loss was 63,234 chips.

**Rotation changed the picture.** The default reached +30,000 in three of 12 rotating matches and won one table. Red River contributed +159,367 chips across 114 rotating hands. Pineapple contributed −1,601 across 90 hands despite a positive mean when tested alone. Those observations vary with seat, depth and the preceding orbit. The rotating schedules need their own holdout runs.

**One EV cap produced identical scores.** The 10 BB cap matched default ending P&L in all 72 paired matches. Removing both prize and setup reduced Short Deck P&L by 183.5 BB/100 on average, with an approximate paired 95% half-width of 144.4. Red River and the rotating mix also fell on average, with intervals spanning zero. The PLO pairs did not change. Keep the overlay as a control in the next study while testing its individual mechanisms on more seeds.

The matrix recorded zero hero exceptions or coerced actions across 32,371 requests. The two control arms recorded zero across another 9,712. Peak measured CPU time in the matrix was 432.6 ms for PLO and 112.9 ms for Pineapple. The in-process harness does not enforce the wall-clock deadline. PLO has the narrowest timing margin and should go first in sandbox stress testing.

<details>
<summary>Secondary results for each homogeneous lineup</summary>

| Variant | Lineup | Median net | ≥+10k | ≥+30k | 1st | VPIP / PFR | Rebuys | Worst / best hand |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| NLHE | Station | +5,778 | 6 | 4 | 6 | 7.7% / 0.2% | 0 | -11,000 / +48,100 |
| NLHE | Random | +1,725 | 3 | 1 | 1 | 5.0% / 1.6% | 1 | -8,950 / +39,552 |
| NLHE | Aggro | +11,025 | 6 | 4 | 0 | 5.0% / 1.0% | 5 | -10,000 / +68,901 |
| NLHE | Equity | -2,119 | 2 | 0 | 1 | 17.1% / 10.7% | 10 | -24,352 / +17,877 |
| NLHE | Tight value | -4,589 | 2 | 0 | 1 | 14.5% / 11.1% | 4 | -10,300 / +10,100 |
| NLHE | Wide jam | -5,725 | 2 | 1 | 0 | 3.6% / 1.4% | 12 | -10,000 / +37,300 |
| NLHE | Mirror | +480 | 0 | 0 | 3 | 11.5% / 9.7% | 2 | -10,000 / +9,700 |
| PLO | Station | +47,652 | 9 | 8 | 9 | 19.6% / 7.9% | 1 | -9,849 / +50,538 |
| PLO | Random | +10,240 | 6 | 0 | 1 | 11.9% / 5.4% | 0 | -4,141 / +23,024 |
| PLO | Aggro | +11,418 | 7 | 1 | 1 | 15.7% / 6.2% | 2 | -23,946 / +38,872 |
| PLO | Equity | +31,958 | 9 | 6 | 8 | 32.7% / 12.9% | 4 | -19,119 / +33,235 |
| PLO | Tight value | +6,933 | 3 | 0 | 5 | 26.0% / 11.3% | 2 | -10,050 / +11,296 |
| PLO | Wide jam | +1,675 | 2 | 0 | 0 | 5.0% / 4.2% | 0 | -14,000 / +19,400 |
| PLO | Mirror | -3,828 | 2 | 1 | 1 | 26.8% / 10.5% | 4 | -21,540 / +18,110 |
| Red River | Station | +75,716 | 10 | 9 | 10 | 21.4% / 11.9% | 1 | -14,052 / +66,037 |
| Red River | Random | +4,482 | 3 | 1 | 0 | 11.3% / 6.7% | 4 | -10,110 / +32,371 |
| Red River | Aggro | +9,502 | 6 | 2 | 0 | 13.9% / 8.1% | 9 | -10,000 / +30,700 |
| Red River | Equity | +3,262 | 5 | 1 | 1 | 35.7% / 15.7% | 10 | -51,726 / +40,280 |
| Red River | Tight value | -7,848 | 4 | 1 | 3 | 30.2% / 14.7% | 7 | -10,050 / +10,150 |
| Red River | Wide jam | +6,424 | 5 | 0 | 0 | 6.3% / 5.2% | 4 | -10,000 / +28,650 |
| Red River | Mirror | +349 | 3 | 0 | 1 | 26.8% / 12.1% | 10 | -20,322 / +19,406 |
| Short Deck | Station | +17,084 | 8 | 4 | 9 | 18.8% / 8.1% | 1 | -10,000 / +50,000 |
| Short Deck | Random | +4,295 | 3 | 0 | 0 | 8.3% / 4.4% | 3 | -9,225 / +25,692 |
| Short Deck | Aggro | -150 | 4 | 1 | 0 | 14.3% / 5.8% | 6 | -16,176 / +35,248 |
| Short Deck | Equity | -3,637 | 2 | 1 | 2 | 35.3% / 14.9% | 18 | -51,165 / +29,757 |
| Short Deck | Tight value | -1,432 | 4 | 0 | 4 | 27.8% / 12.7% | 6 | -12,307 / +18,128 |
| Short Deck | Wide jam | +3,612 | 4 | 1 | 0 | 4.8% / 3.2% | 6 | -10,000 / +29,700 |
| Short Deck | Mirror | -7,965 | 2 | 0 | 2 | 27.8% / 11.3% | 12 | -12,145 / +11,762 |
| Crazy Pineapple | Station | +49,334 | 11 | 7 | 8 | 18.5% / 7.3% | 1 | -10,000 / +50,512 |
| Crazy Pineapple | Random | +6,695 | 4 | 2 | 0 | 9.5% / 5.4% | 1 | -6,965 / +20,041 |
| Crazy Pineapple | Aggro | +14,648 | 7 | 3 | 0 | 12.9% / 5.4% | 3 | -17,850 / +41,050 |
| Crazy Pineapple | Equity | +18,413 | 8 | 4 | 4 | 32.1% / 12.7% | 7 | -10,718 / +71,474 |
| Crazy Pineapple | Tight value | +5,525 | 6 | 1 | 6 | 26.8% / 11.7% | 4 | -10,000 / +10,365 |
| Crazy Pineapple | Wide jam | +12,624 | 6 | 0 | 0 | 4.6% / 3.2% | 3 | -10,000 / +28,450 |
| Crazy Pineapple | Mirror | +3,646 | 5 | 0 | 3 | 24.6% / 10.9% | 8 | -10,488 / +19,754 |

</details>

The initial 26 local unit tests passed. The later working copy passes 27, including the Pineapple check/fold fixture. Separate five-seat subprocess smoke runs of the initial snapshot covered 12 hands in each fixed variant and dealer’s choice with zero hero errors or timeouts. The slowest observed decision in those smoke runs was 127.5 ms in PLO. Profile deeper stacks and expensive multiway paths under the official CPU quota before using that figure to set a production budget. The older `evaluate_bot.py --holdout` on the initial snapshot fails on missing opponent `seat` when its `holdem` key routes into the new-variant path. It also disables the default shove overlay. [Legacy harness](evaluate_bot.py#L568) · [Variant estimator](bot.py#L416) · [Subprocess runner](pokerbots-starter/local_match.py) · [Sandbox limits](day2-newvariants-spec.md#L79)

## Day 2 isolates a Pineapple sizing failure

The 150-hand Day 2 export reports rank 79 and a net loss of 20,000 chips. Pineapple lost **37,512 chips in 14 hands**, while the other variants gained 17,512. Hand 16525 accounts for 36,176 of the loss, or 96.4% of the variant deficit. The other 13 hands netted −1,336, including a +8,454 KK value hand and a −9,607 two-pair collision. The sample spans about six minutes of completed hands and three 50-hand table assignments. Its 2.45-second mean gap suggests about 980 hands over 40 minutes at the same pace. [Round summary](pokerbots-data-3/rounds.csv) · [Hands](pokerbots-data-3/hands.csv) · [Variant breakdown](pokerbots-data-3/variants.csv)

In **16525**, the bot correctly discarded 5♦ and held Q♥ J♠ with top pair on J♥ 8♦ 2♣. The eventual caller held A♦ 8♣. Hero had **79.4%** against those retained cards on the flop. After the A♠ turn hero had second pair and **4.7%**, with only two jacks winning. The bot bet **35,776 into 1,000**, risking more than 90% of its 39,461-chip starting stack. Round net score went from +29,461 to −6,715. With that called equity, a simplified fold-or-call model needs about **97% folds** to break even with the shove. The percentages enumerate all legal runouts with the known hero discard removed and unknown cards marginalized. The caller’s actual holdings were hidden at decision time. [Hands](pokerbots-data-3/hands.csv) · [Actions](pokerbots-data-3/actions.csv) · [Showdowns](pokerbots-data-3/showdowns.csv)

Rebuilding that public turn state reproduced the exact raise using the initial snapshot. Its prize branch forecast 21.57% target reach versus 9.63% for the baseline and +1,406.5 chips of incremental modeled EV. Its guard approved at **65.4% conditioned showdown equity**. The postflop stack-in guard uses the same opponent distribution as ordinary conditioned equity. The prize forecast discounts equity by eight points for a call and caps the default fold prior at 75%. Those approximations fail to model how a caller selects hands against a 35.8× pot bet. An exact sensitivity calculation with all compatible three-card holdings and the bot’s own discard heuristic puts hero at 62.7% versus flop pair-or-better and 8.0% versus turn two-pair-or-better. Even at 75% folds, the bet needs 45.2% equity against calls to break even on chips. The 3 BB and 10 BB EV caps and a 50 BB speculative cap all preserved the shove in replay. With the overlay off, the pre-change bot bet 750. The latest `pineapple_fold` branch checked. [Version 7 settings](pokerbots-data-3/settings.csv) · [Variant range model](bot.py#L416) · [Risk guard](bot.py#L882) · [Prize selection](bot.py#L969)

In **16788**, bottom two pair held 8.6% against the shown higher two pair on the flop. The final call required 17.2% equity on the actual pot price. The replay used 76.1% for hero both when raising to 6,020 and after the opponent reraised again. The collision is ordinary card variance. The failure to adjust after successive raises supports testing action- and size-conditioned ranges as a separate fix. Turning the overlay off reduced the earlier raise to 4,556 in replay. A different raise could elicit a different response, so later actions from the played hand only diagnose pricing. [Actions](pokerbots-data-3/actions.csv) · [Showdowns](pokerbots-data-3/showdowns.csv) · [Conditioning logic](bot.py#L439)

The later working copy, SHA-256 `14dab403772774f207cddeca02474147ba4e53348fb527281678cb85652a9bfe`, checks or folds before either regular strategy in Pineapple. To measure its opportunity cost, I reran the same paired 12×42-hand seeds against fixed opponents, with the initial snapshot supplying mirror opponents in all arms. The narrower policy disables the prize and setup overlay only in Pineapple and keeps normal betting, discards and the matched-risk guard. The follow-up adds 9,072 hands across the two alternatives. [Working-copy branch](bot.py#L683) · [Benchmark runner](#reproduce-the-six-seat-benchmark)

| Mixed lineup and policy | Net BB/100 | Preflop raise rate | ≥+30k out of 12 | Worst hand |
|---|---:|---:|---:|---:|
| Pineapple, initial default | +495.8 | 7.1% | 3 | −63,234 |
| Pineapple, current check/fold | −20.7 | 0.0% | 0 | −100 |
| Pineapple, overlay off | +545.8 | 7.1% | 3 | −18,781 |
| Rotation, initial default | +441.3 | 7.9% | 3 | −28,050 |
| Rotation, current check/fold in Pineapple | +435.6 | 6.0% | 2 | −9,900 |
| Rotation, overlay off in Pineapple | +436.1 | 7.9% | 3 | −27,255 |

Check/fold lost chips in all eight fixed Pineapple lineups. Disabling the overlay retained the pre-change mean against stations and aggro, and was +50.0 ± 295.3 BB/100 versus the initial policy on the paired mixed tables. In rotation the paired mean difference was −5.2 ± 73.4 BB/100. Treat the worst-hand differences as observed tails from short runs. The current check/fold is an emergency brake. Test overlay-off as the aggressive replacement, put both live hands into the regression set, and require stronger evidence of called value before permitting deep overbets again.

## Payout and range errors can drive expensive decisions

The normal betting path runs the original baseline, then `prize_chase` or a setup raise, then the matched-risk guard. The later Pineapple check/fold branch exits that path before the baseline. NLHE baseline sizing uses roughly 65% pot and equity against random hands, with the position-calibrated reference switched off. The four other variants use a shared opponent-count baseline with lower opening thresholds in late position, roughly 75% or 85% pot sizing, and up to pot for stronger PLO hands. They condition equity when facing a raise, but typically revert to random ranges when checked to despite earlier action. This creates opportunities to improve both initiative against overfolders and pricing against tight continuing ranges. [Decision path](bot.py#L672) · [Original and variant baselines](bot.py#L1382)

**Fix payouts before fitting urgency.** The heads-up prize forecast treats crossing the target as permanent success and uses one, two or four stylized future opportunities, each with a fixed 35% availability and 55% win assumption. It uses fractional showdown equity as a win probability and prices ordinary raises as though a call ends the betting. In a reproduced fixture with a royal flush on the NLHE board, both players have committed 1,000 and hold 9,000 behind. Given a +4,000 target and a check to hero, the bot raises to 9,000 and forecasts 24.94% qualification against 19.25% for the reference action. A call always chops for zero net and a fold earns +1,000. The model invented a called full-pot win. PLO hits a similar modeling boundary when a legal pot-sized raise leaves chips for later streets. [Forecast](bot.py#L337) · [Action outcomes](bot.py#L969) · [Pot-limited raise requests](pokerbots-starter/pokerbots/engine/table.py#L157)

Price each pot layer against its eligible players, including refunds, ties, future betting and covering stacks. For example, calling 4,000 with 6,000 committed against a 10,000 stack-in and a separate 1,000 all-in can win an 18,000 side pot while losing the 3,000 main pot. One equity estimate against the whole field misses that payoff. Keep the matched-risk guard as a comparison, and score fold, call and smaller raises after a large candidate fails its gate. The current fallback can fold a profitable call, while the generic all-in bar can veto a priced stack-in against a wide range. [Current guard](bot.py#L863) · [Side pots](pokerbots-starter/pokerbots/engine/table.py#L414)

Day 1 exports contain 605 NLHE hands and cover older revisions. The two raw 20% threshold stints lost 393,171 chips over 273 hands. In their 178 nominal preflop full-stack raises the first responder folded 148 times, yet hero still went to showdown 77 times. Those showdowns lost 437,811 chips in aggregate. Estimate **joint** fold probability and conditional called payouts across the remaining seats before committing a stack. Those records identify failure cases and pace variation. The live revision changes also coincided with different cards, opponents and stacks. [Rounds](pokerbots-data-2/rounds.csv) · [Actions](pokerbots-data-2/actions.csv) · [Showdowns](pokerbots-data-2/showdowns.csv) · [Revision analysis](research-proposal-7.md)

## Aggressive actions should match the opponent and the game

Start with position-based opens at **2.0–2.6 BB**, larger value isolation of limpers and called bets that set up a profitable next-street bet. Test one-third, half, three-quarter and pot-sized arms where legal. Against overfolders, use small late-position steals and selective heads-up continuation bets. As a price check, a half-pot pure bluff needs more than one-third joint folds if the only outcomes are winning the pot immediately or losing the wager. Against calling stations, size up strong value, widen thin value where worse hands demonstrably call, and cut pure bluffs. Against random and loose-aggressive players, include value reraises and check-induce lines. Against wide jammers, test priced calls and premium reshoves using an initiating jam range distinct from the range that calls our shove. Against tight value bots and trappers, attack their weak unopened spots and use a stronger conditional range for expensive responses. In mixed or newly reseated groups, start with population priors and small pressure until there is evidence for larger deviations. [Opponent-model methods](https://proceedings.mlr.press/v5/johanson09a.html) · [Observed shove responses](bot.py#L1606)

Estimate folds, calls and reraises per response opportunity by variant, street, position, size, effective depth and team. Shrink sparse team reads toward population estimates and decay them when responses shift. Showdown hands inform conditional ranges among players who reached showdown. Include unshown holdings as latent in the range model. Evaluate depth buckets under 25 BB, 25–60 BB, 60–150 BB and over 150 BB alongside pot-to-stack ratios. Test capped stack-ins at short and mid depth, two-street value at starting depth, and deep value bets against demonstrably wide callers. Size by matched downside and what worse hands are likely to pay. [Current response prior](bot.py#L816) · [Live table state](day2-newvariants-spec.md#L55) · [Opponent modeling](https://www.cs.cmu.edu/~sandholm/opponentModeling.aamas11.pdf)

| Variant | Original betting behavior | First aggressive experiment |
|---|---|---|
| NLHE | Random-range default with limited positional setup opens. | Open a wider tested button and cutoff range, isolate limpers with value, and use range-aware three-bets and continuation bets. Measure steal success and paid value separately. |
| PLO | Exact two hole cards plus three board cards. Pot caps respected. The fast hand prior scores disjoint pairs. | Pot or near-pot strong nut and redraw draws against sticky callers. Compare half-pot and pot sizing with combinations that can continue after a raise. Evaluate each side pot and future street. |
| Red River | A red fifth card can lead to a sixth card and another betting street. | Compare redraw-backed pressure on the first river with delayed polarized betting on `river2`. Test black fifth-card endings separately. |
| Short Deck | Correct 36-card deck, ace-low straight and flush-over-full-house ranking. | Train position and continuer ranges for the 36-card deck. Test pressure with nut-flush blockers and strong redraws on favorable textures, especially against overpair-heavy lines. |
| Crazy Pineapple | Compares all three hero discards on shared runouts and models opponents keeping two from three. | Compare present discard, best made hand and equity-aware choices on held-out runouts. Raise strong value and draws against modeled retained pairs and exclude the known discarded card. |

Variant results should also survive the rotating schedule with persistent stacks and reads. When a format changes, retain shared player tendencies and weight format-specific observations more heavily. [Variant equity and discard](bot.py#L378) · [Discard callback](bot.py#L653) · [Engine rules](pokerbots-starter/pokerbots/engine/variants.py#L51)

## Use time, cover and net score to set urgency

At 40 minutes, rank every entry by stack minus all buy-ins, with prior-round scores carried in only if the leaderboard is cumulative for the requested finish. The operative cutoff is the sixth-highest opposing score. Use the confirmed tie rule or publish strict and inclusive bounds. Track stack, net score, remaining rebuys, covering depth and the projected cutoff separately. A 40,000-chip stack scores +30,000 after one buy-in and +20,000 after two. A rebuy increases the stack and buy-in expense equally at the moment of rebuy, leaving the already-realized loss in the score. [Format and scoring](day2-newvariants-spec.md#L7)

For each legal action, estimate a distribution over immediate payouts, stack and opponent-score changes. Score the action by averaging the estimated probability of top six from each resulting state. Precompute that continuation value by time remaining, variants, effective cover and projected cutoff, then use chip EV to break close scores. This values an intermediate pot by the later opportunities it creates. When there is one hand left and hero needs +80 BB, a +15 BB gain leaves the gap open. An action that wins +100 BB 40% of the time and loses 100 BB otherwise can qualify on that same hand. With an 80 BB cushion, the loss branch of that action can reverse the preference. Start with synthetic cutoff checks at +10k, +25k, +50k and +100k chips and replace their weights with full-field data as available. The checked-in `GameState` exposes hand number and live parameters. Use a manual projected-cutoff gap and clock control unless the official interface provides those fields. Pool the table’s action pace across recent hands to estimate opportunities remaining. [Bot state](pokerbots-starter/pokerbots/bot.py#L108) · [Live controls](day2-newvariants-spec.md#L105)

| Elapsed time | Proposed policy to test |
|---|---|
| 0–25 min | Open, isolate and value bet from the first orbit. Prefer edges that grow playable depth and create a second covered win. Run a chip-EV-led candidate with rank-aware action selection. |
| 25–35 min | Refresh the projected sixth-place gap and cover after reseats. When behind, expand profitable covered aggression and compare 3 BB and 10 BB sacrifice caps where modeled qualification increases. When ahead, keep favorable pressure and compare the loss branch with the remaining cushion. |
| 35–40 min | Price the actual number of remaining opportunities. When a single covered swing can change qualification, test 10 BB and 25 BB sacrifice budgets against the smaller-action baseline. Preserve qualifying buffers when a marginal pot risks giving them up. |

Use these as simulated checkpoint bands. A larger bet earns priority only if weaker hands continue often enough, its folds add enough score, or its called payout materially improves qualification. The clock and gap should override a coarse phase when the hand stream is unusually slow or fast.

## Promote on paired 40-minute field results

First replay Day 2 hands 16525 and 16788, the royal-board chop, incomplete all-in reopen, PLO cap with chips behind, Red River six-card runout, Short Deck rankings, Pineapple discard and layered side pots. Replay the historical premium and deep-loss examples through the first changed decision, then use legal branching simulations for the alternatives. Measure runtime by variant and street, including guard reruns, discards and long multiway histories. [Variant tests](evaluate_bot.py#L449) · [Historical fixtures](research-proposal-7.md)

Screen the current default, overlay off, guarded threshold stress control and selective aggression in paired fixed-hand games. Test `reference_policy` as an NLHE opening and blind-defense comparison. Add one mechanism at a time, then test interactions among initiative, value sizing, response ranges, payout logic and rank urgency. Hold out tighter trappers, opponents that adapt after repeated raises, and several mixed profiles. Use common deal streams and separate streams for opponents, timing and reseats. Rotate hero seats and keep each reused seed in a single statistical cluster. [NLHE reference](bot.py#L488) · [Duplicate-match precedent](https://martin.zinkevich.org/publications/competition.pdf) · [Common random numbers](https://doi.org/10.1287/mnsc.38.6.884)

Run the preselected finalist against the default in paired 40-minute fields of 110, 120 and 140 entries. Use six-seat tables where possible, stable team IDs, the documented reshuffle after 50 hands or three minutes, 50 capped rebuys, and the last-hand completion rule. Model concurrent tables and settle each action after the greater of compute time and the sampled reveal delay, subject to timeout and the end-of-round rule. Count discards and extra streets as decisions. The Day 2 file specifies 0.07–0.29 seconds of reveal pacing and a one-second action limit. Its schedule section still describes Day 1. Test balanced, skewed and single-variant schedules until the actual rotation is confirmed. Historical mean completion rates imply roughly 21, 145 and 940 hands over 40 minutes. Use the first two as slow stress cases and test roughly 400, 700 and 1,200 hands in fixed-hand sensitivity runs for the revised pacing. Track the actual hand counts in each clock simulation. [Day 2 rules](day2-newvariants-spec.md#L7) · [Hand timestamps](pokerbots-data-2/hands.csv) · [Engine pacing](pokerbots-starter/pokerbots/engine/driver.py#L24)

Use three named field scenarios until leaderboard and table data support calibrated weights. In a loose field, give calling stations, aggressive players and wide jammers most seats. In a balanced field, spread seats across the benchmark archetypes and vary individual rules and thresholds. In a tough field, give most seats to value-aware, trapping and adapting opponents. Treat the expected 6/N qualification rate in an exchangeable field with fair ties as a simulator check. It is 5.45% at 110 entries.

Run a pilot of 200–300 independent tournament pairs to estimate the fraction where exactly one policy qualifies. At 10% discordance, roughly 2,000 independent pairs give about 80% power to detect a true +2-point lift against zero at a nominal 5% two-sided threshold. If exact full-field runs are too expensive, use a faster event-driven simulator only after checking its clock, score upper tail and qualifying cutoff on held-out starter-engine runs. Report an inconclusive result if the verified simulator cannot supply the required precision. [Paired evaluation precedent](https://arxiv.org/html/1612.06915) · [Binomial intervals](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)

Freeze the candidate, field weights, scenarios and sample size after the pilot. Promote if the held-out gains are **at least 2 percentage points in top-six rate** over the current default and the paired 95% interval excludes zero on the declared primary mix. Bootstrap complete tournament pairs and report both discordant counts, final ranks, score quantiles, drawdowns and results by scenario. Include the score and rank changes of opponents near sixth when their chips move. Before release, require correct settlement and zero invalid actions or timeouts in the frozen sandbox stress run. Target at most 400 ms at the 99th percentile and use a legal, cached fallback before 800 ms on the half-core sandbox. Treat those times as proposed engineering targets and measure them directly under the official quota. [Action deadline](day2-newvariants-spec.md#L16) · [Sandbox limits](day2-newvariants-spec.md#L79)

## Reproduce the six-seat benchmark

Run these commands from the repository root with the matching bot snapshots and starter engine. The baseline run used Python 3.14.7. From the later working copy, the snippet recovers the original bytes by removing the check/fold branch and verifies their hash. The fixed-hand harness measures bot CPU time without imposing timeouts. Use the starter subprocess runner separately for wall-clock smoke tests.

```bash
poker_eval_dir=$(mktemp -d)
awk '/^<!-- BENCHMARK START -->$/{inside=1;next} /^<!-- BENCHMARK END -->$/{inside=0} inside && !/^```/' research-proposal-8.md > "$poker_eval_dir/benchmark.py"
python3 -B - "$poker_eval_dir" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

out = Path(sys.argv[1])
current = Path('bot.py').read_bytes()
assert sha256(current).hexdigest() == '14dab403772774f207cddeca02474147ba4e53348fb527281678cb85652a9bfe'
before = current.replace(
    b'            if getattr(state, "variant", "nlhe") == "crazy_pineapple":\n'
    b'                action, policy = (Check() if state.can_check else Fold()), "pineapple_fold"\n'
    b'            elif settings.get("strategy", LIVE_PARAMETERS["strategy"]["default"]) == "threshold":\n',
    b'            if settings.get("strategy", LIVE_PARAMETERS["strategy"]["default"]) == "threshold":\n',
)
assert sha256(before).hexdigest() == '4aa51bee4bd9900a2f65150b0050557ea781e1a90a6f0442dc640445eb18965b'
(out / 'bot.py').write_bytes(before)
(out / 'fold_bot.py').write_bytes(current)
PY
python3 -B "$poker_eval_dir/benchmark.py" --mode matrix --out "$poker_eval_dir/matrix.jsonl"
python3 -B "$poker_eval_dir/benchmark.py" --mode ablations --out "$poker_eval_dir/ablations.jsonl"
python3 -B "$poker_eval_dir/benchmark.py" --mode pineapple --out "$poker_eval_dir/pineapple.jsonl"
PYTHONDONTWRITEBYTECODE=1 python3 -B evaluate_bot.py --test
```

Each output row is one match. Group by variant, lineup and profile. With a 100-chip big blind and 42 hands, net chips divided by 42 gives BB/100. For a cell, report the mean and a half-width of 2.201 times the match-level standard error. For policy differences, match rows by seed and apply that calculation to the paired differences. Each match uses the exact initial deal for its seed, with opponent decision randomness keyed by seat, hand, street and decision index. Differences in actions and surviving stacks can still change later play.

<details>
<summary>Benchmark runner and opponent definitions</summary>

<!-- BENCHMARK START -->
```python
"""Six-seat benchmark for the current bot using the starter hand engine."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
import argparse
import json
import random
import sys
from time import thread_time_ns

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd()),
                str(Path.cwd() / "pokerbots-starter")]
from bot import MyBot
from bots.house.aggro_bot import AggroBot
from bots.house.calling_station import CallingStation
from bots.house.equity_bot import EquityBot
from bots.house.random_bot import RandomBot
from pokerbots import AllIn, Bot, Call, Check, Fold, Raise
from pokerbots.bot import GameState, HandResult, RoundInfo
from pokerbots.engine.table import Hand, Player
from pokerbots.engine.variants import VARIANTS
from pokerbots.helpers import equity, pot_odds


class TightValue(Bot):
    def get_action(self, state):
        preflop = state.street == "preflop"
        opponents = len(state.active_opponents)
        fair = 1 / (opponents + 1)
        eq = equity(state.hole, state.board, opponents, state.variant,
                    iterations=48)
        due = state.to_call
        need = pot_odds(due, state.pot)
        value = max(0.33, fair + (0.15 if preflop else 0.17), need + 0.14)
        if eq >= value and state.can_raise:
            target = state.my_player.bet + due + round(0.66 * (state.pot + due))
            return Raise(max(state.min_raise_to, min(state.max_raise_to, target)))
        if state.can_check:
            return Check()
        floor = fair + 0.08 if preflop else 0.16
        return Call() if eq >= max(floor, need + 0.085) else Fold()


class WideJam(Bot):
    def get_action(self, state):
        opponents = len(state.active_opponents)
        eq = equity(state.hole, state.board, opponents, state.variant,
                    iterations=48)
        if state.can_raise and eq >= 0.20:
            return AllIn()
        if state.can_check:
            return Check()
        if eq >= max(0.20, pot_odds(state.to_call, state.pot) - 0.07):
            return Call()
        return Fold()


FACTORIES = {
    "station": CallingStation, "random": RandomBot, "aggro": AggroBot,
    "equity": EquityBot, "tight": TightValue, "jam": WideJam,
    "mirror": MyBot,
}
MIXED = ["station", "aggro", "equity", "tight", "jam"]
PROFILES = {
    "default": {},
    "off": {"shove_policy": "off"},
    "10bb": {"prize_risk": "10_bb"},
    "fold_only": {},
    "pineapple_overlay_off": {},
}


def one_match(job):
    variant_name, lineup, profile, rep, hands, start = job
    hero = rep % 6
    seed = start + rep
    deck_rng = random.Random(seed)
    variant_rng = random.Random(seed + 200000)
    deal_seeds = [deck_rng.getrandbits(64) for _ in range(hands)]
    opponents = MIXED[:] if lineup == "mixed" else [lineup] * 5
    random.Random(seed + 300000).shuffle(opponents)
    opponents.insert(hero, "hero")
    hero_factory = MyBot
    if profile == "fold_only":
        from fold_bot import MyBot as hero_factory
    bots = [hero_factory() if name == "hero" else FACTORIES[name]() for name in opponents]
    names = [str(i) for i in range(6)]
    stacks = [10000] * 6
    rebuys = [0] * 6
    total = Counter()
    by_variant = {}
    info = RoundInfo({"starting_stack": 10000, "big_blind": 100, "max_rebuys": 50})
    settings = [{"bot_logging": "off", **(PROFILES[profile] if i == hero else {})}
                for i in range(6)]
    for i, player in enumerate(bots):
        player.on_round_start(info)
    variant_order = []
    for h, deal_seed in enumerate(deal_seeds):
        if h % 30 == 0:
            variant_order = list(VARIANTS)
            variant_rng.shuffle(variant_order)
        key = variant_order[(h // 6) % 5] if variant_name == "dealers_choice" else variant_name
        counts = by_variant.setdefault(key, Counter())
        if profile == "pineapple_overlay_off" and key == "crazy_pineapple":
            settings[hero]["shove_policy"] = "off"
        elif profile == "pineapple_overlay_off":
            settings[hero]["shove_policy"] = "prize_chase"
        live = [i for i, stack in enumerate(stacks) if stack]
        if len(live) < 2:
            break
        hand = Hand(f"{seed}-{h}", VARIANTS[key],
                    [Player(names[i], names[i], stacks[i]) for i in live],
                    h % len(live), 50, 100, random.Random(deal_seed))
        for seat, i in enumerate(live):
            state = GameState({**hand.view(seat), "hand_number": h + 1,
                               "time_limit_ms": 1000, "parameters": settings[i]})
            bots[i].on_hand_start(state)
        acted = Counter()
        vpip = pfr = False
        hero_seat = live.index(hero) if hero in live else None
        while (req := hand.request()) is not None:
            seat = req.idx
            i = live[seat]
            state = GameState({**hand.view(seat, req), "hand_number": h + 1,
                               "time_limit_ms": 1000, "parameters": settings[i]})
            n = acted[(seat, state.street)]
            acted[(seat, state.street)] += 1
            random.seed(f"{seed}/{h}/{i}/{state.street}/{n}")
            t0 = thread_time_ns()
            try:
                action = (bots[i].get_discard(state) if req.kind == "discard"
                          else bots[i].get_action(state)).to_wire()
                ms = (thread_time_ns() - t0) / 1e6
                source = "bot"
            except Exception as exc:
                action = hand.default_action(req)
                ms = (thread_time_ns() - t0) / 1e6
                source = "error"
                counts["hero_error" if i == hero else "other_error"] += 1
                counts[f"error_{type(exc).__name__}"] += 1
            rec = hand.act(seat, action, source)
            counts["table_requests"] += 1
            if i == hero:
                counts["hero_requests"] += 1
                counts[f"n_{state.street}"] += 1
                counts["cpu_max_us"] = max(counts["cpu_max_us"], round(ms * 1000))
                counts["cpu_over_1000"] += ms > 1000
                counts["coerced"] += rec.get("source") == "coerced"
                kind = rec["action"]
                counts["raises"] += kind == "raise"
                counts["cap_raises"] += kind == "raise" and rec["amount"] == state.max_raise_to
                counts["stack_raises"] += (kind == "raise"
                                           and hand.players[seat].stack == 0)
                counts["guard_focus"] += (kind == "call" and state.to_call >= 2500)
                if state.street == "preflop":
                    vpip = vpip or kind in ("call", "raise")
                    pfr = pfr or kind == "raise"
            else:
                counts["other_coerced"] += rec.get("source") == "coerced"
        for seat, i in enumerate(live):
            result = hand.result["players"][seat]
            stacks[i] = result["stack"]
            if i == hero:
                pnl = result["delta"]
                counts["hands"] += 1
                counts["vpip"] += vpip
                counts["pfr"] += pfr
                counts["pnl"] += pnl
                counts["loss_100bb"] += pnl <= -10000
                counts["win_100bb"] += pnl >= 10000
                counts["worst_hand"] = min(counts["worst_hand"], pnl)
                counts["best_hand"] = max(counts["best_hand"], pnl)
                counts["showdowns"] += result["shown"] is not None
            bots[i].on_hand_end(HandResult(hand.result_for(seat)))
            if not stacks[i] and rebuys[i] < 50:
                rebuys[i] += 1
                stacks[i] = 10000
                if i == hero:
                    counts["rebuys"] += 1
        assert sum(stacks) == 10000 * (6 + sum(rebuys))
        total["peak_stack"] = max(total["peak_stack"], stacks[hero])
        net = stacks[hero] - 10000 * (1 + rebuys[hero])
        total["peak_pnl"] = max(total["peak_pnl"], net)
        total["max_drawdown"] = max(total["max_drawdown"], total["peak_pnl"] - net)
    pnls = [stack - 10000 * (1 + buys) for stack, buys in zip(stacks, rebuys)]
    assert sum(row["pnl"] for row in by_variant.values()) == pnls[hero]
    return {"variant": variant_name, "lineup": lineup, "profile": profile,
            "seed": seed, "pnl": pnls[hero], "first": pnls[hero] > max(pnls[:hero] + pnls[hero+1:]),
            "totals": dict(total), "by_variant": by_variant}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--hands", type=int, default=42)
    ap.add_argument("--seed", type=int, default=1206000)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", choices=["matrix", "ablations", "pineapple"], required=True)
    args = ap.parse_args()
    variants = [*VARIANTS, "dealers_choice"]
    if args.mode == "matrix":
        cells = [(v, opp, "default") for v, opp in product(VARIANTS, (*FACTORIES, "mixed"))]
        cells.append(("dealers_choice", "mixed", "default"))
    elif args.mode == "ablations":
        cells = list(product(variants, ["mixed"], ["off", "10bb"]))
    else:
        arms = ["fold_only", "pineapple_overlay_off"]
        cells = [("crazy_pineapple", opp, arm)
                 for arm, opp in product(arms, (*FACTORIES, "mixed"))]
        cells.extend(("dealers_choice", "mixed", arm) for arm in arms)
    jobs = [(v, opp, arm, r, args.hands, args.seed)
            for (v, opp, arm), r in product(cells, range(args.n))]
    with ProcessPoolExecutor(max_workers=args.workers) as pool, open(args.out, "w") as stream:
        for i, result in enumerate(pool.map(one_match, jobs)):
            stream.write(json.dumps(result) + "\n")
            stream.flush()
            if (i + 1) % args.n == 0:
                print(i + 1, len(jobs), result["variant"], result["lineup"], result["profile"], flush=True)


if __name__ == "__main__":
    main()
```
<!-- BENCHMARK END -->

</details>

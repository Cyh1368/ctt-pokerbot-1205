from json import dumps
from math import log2
from time import perf_counter
from random import Random
from fractions import Fraction
from functools import lru_cache
from collections import Counter, defaultdict
from itertools import combinations

from pokerbots import AllIn, Bot, Call, Check, Discard, Fold, Raise
from pokerbots.cards import full_deck, is_red, parse_many
from pokerbots.evaluator import evaluate, evaluate_omaha
from pokerbots.helpers import equity


LIVE_PARAMETERS = {
    "strategy": {
        "type": "choice", "label": "Bot strategy",
        "options": ["original", "threshold"], "default": "original",
    },
    "shove_equity": {
        "type": "number", "label": "Minimum equity to go all-in (threshold strategy)",
        "min": 0.0, "max": 1.0, "default": 0.20,
    },
    "bot_logging": {
        "type": "choice", "options": ["off", "compact", "debug"], "default": "compact",
    },
    "shove_policy": {
        "type": "choice", "options": ["off", "value", "chase", "top_three", "deep_top_three", "prize_chase"], "default": "prize_chase",
    },
    "chase_target": {
        "type": "integer", "label": "Net chips needed this hand to take the lead",
        "min": 0, "max": 500000, "default": 0,
    },
    "top_three_target": {
        # Objective for the opt-in top_three / deep_top_three presets only.
        "type": "integer", "label": "Net chips needed from hand start to reach a top-three mark",
        "min": 0, "max": 500000, "default": 22350,
    },
    "top_six_target": {
        # Deployed prize objective (research-proposal-8): a manual projected
        # top-six cutoff gap, replacing the fixed +22,350 inherited from the
        # top-three objective. Placeholder pending full-field calibration; the
        # proposal starts synthetic cutoff checks at +10k/+25k/+50k/+100k.
        "type": "integer", "label": "Projected top-six cutoff gap (net chips from hand start)",
        "min": 0, "max": 500000, "default": 10000,
    },
    "hands_remaining": {
        "type": "choice", "options": ["many", "some", "few"], "default": "few",
    },
    "risk_budget": {
        # Also controls opening and value-bet thresholds in the new formats.
        "type": "choice", "options": ["chip_ev", "moderate", "aggressive"], "default": "aggressive",
    },
    "prize_risk": {
        "type": "choice", "options": ["3_bb", "10_bb", "25_bb", "uncapped"], "default": "uncapped",
    },
    "matched_risk_guard": {
        "type": "boolean", "label": "Universal matched-risk check on shoves and calls",
        "default": True,
    },
    "speculative_risk_bb": {
        "type": "integer", "label": "Maximum speculative exposure in big blinds",
        "min": 25, "max": 200, "default": 100,
    },
    "speculative_stack_fraction": {
        "type": "number", "label": "Maximum speculative fraction of a deep stack",
        "min": 0.1, "max": 1.0, "default": 0.25,
    },
    "geometric_value": {"type": "boolean", "default": False},
    "selective_steal": {"type": "boolean", "default": False},
    "calibrated_preflop": {"type": "boolean", "default": True},
    "street_range_weights": {"type": "boolean", "default": True},
    "reference_policy": {"type": "boolean", "default": False},
    "river_policy": {
        "type": "choice", "options": ["off", "standard", "boundary", "control", "range", "range_standard", "range_value"],
        "default": "off",
    },
    "scale_river_sizes": {"type": "boolean", "default": False},
    "river_prior_weight": {
        "type": "number", "min": 0.1, "max": 20, "default": 1,
    },
}

RANKS = "23456789TJQKA"
DECK = tuple(rank + suit for rank in RANKS for suit in "cdhs")

# Cap the geometric turn bet so a shallow-pot line cannot open for many times
# the pot (research-proposal-3 item 4: the old selector preferred a 12x-pot arm).
MAX_GEOMETRIC_TURN_RATIO = 2.0

# Top-three preset (research-proposal-4): opt-in rank-aware stack-ins.
# Effective-stack window (in big blinds) where an initiating jam is a lever;
# deeper stacks keep chip-EV value lines instead of exposing a full stack.
TOP_THREE_MIN_BB, TOP_THREE_MAX_BB = 15, 60
# Minimum starting-hand score to open-jam, by effective-stack bucket.
TOP_THREE_OPEN_SCORE = {"short": 10.5, "mid": 12.0}
# Minimum equity to stack in postflop, by bucket.
TOP_THREE_POSTFLOP_EQ = {"short": 0.60, "mid": 0.64}
# Minimum probability of reaching the target required to jam, by hands left.
TOP_THREE_MIN_REACH = {"few": 0.16, "some": 0.22, "many": 0.28}
# Largest chip-EV sacrifice relative to the action we would otherwise take
# (in big blinds) allowed by the risk budget.
TOP_THREE_RISK_BB = {"chip_ev": 0.0, "moderate": 1.5, "aggressive": 3.0}

# Universal matched-risk guard (research-proposal-7 item 1). Applied after
# strategy selection so no preset can bypass deep-stack exposure pricing. A
# deep all-in must clear a real value bar (far above the raw 20% threshold);
# a weaker one falls back to a capped value raise or a fold. Premium value
# shoves and short/mid-stack jams (below DEEP_GUARD_BB) are untouched.
DEEP_GUARD_BB = 100          # matched downside (BB) where the value bar applies
DEEP_GUARD_STRONG_BB = 150   # stronger bar for very deep speculative exposure
DEEP_GUARD_VALUE = 0.50      # min equity vs the field to keep a deep all-in
DEEP_GUARD_STRONG_VALUE = 0.58
DEEP_GUARD_RAISE = 0.42      # min equity to fall back to a capped value raise


def field(record, name, default=None):
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def coerced(action):
    """True when a history record is not a genuine bot decision.

    The engine records substituted or auto actions with a ``source`` field
    (``coerced``, ``invalid``, ``timeout``, ``auto``) rather than a boolean
    ``coerced`` flag, so a coerced action would otherwise enter opponent reads.
    """
    source = field(action, "source", None)
    if source is not None and source != "bot":
        return True
    return bool(field(action, "coerced", False))


def river_sizes(pot, minimum, maximum, increment=1, mode="boundary"):
    half = (pot // (2 * increment)) * increment
    full = (pot // increment) * increment
    middle = ((3 * pot + 2 * increment) // (4 * increment)) * increment
    sizes = [half, middle, full]
    if mode == "boundary":
        sizes.extend((half + increment, full + increment))
    elif mode == "control":
        sizes.extend(
            ((fraction * pot + 8 * increment) // (16 * increment)) * increment
            for fraction in (10, 14)
        )
    return sorted({size for size in sizes if 0 < size and minimum <= size <= maximum})


def geometric_sizes(pot, effective, minimum, maximum, increment):
    ratios = ((3, 4), (1, 1), (3, 2))
    sizes = {round(Fraction(effective * denominator - numerator * pot,
                            increment * (denominator + 2 * numerator))) * increment
             for numerator, denominator in ratios}
    return sorted(size for size in sizes if minimum <= size <= maximum and 0 < size < effective)


def sizing_arm(size, pot, increment):
    for threshold, denominator in (("half", 2), ("pot", 1)):
        lower = pot // (denominator * increment) * increment
        if size in (lower, lower + increment):
            return threshold, size * denominator > pot
    return Fraction(size, pot)


def straight_high(ranks):
    values = set(ranks)
    if 14 in values:
        values.add(1)
    return next((high for high in range(14, 4, -1)
                 if all(rank in values for rank in range(high - 4, high + 1))), 0)


def rank_hand(cards):
    suits = defaultdict(list)
    counts = Counter()
    for card in cards:
        rank = RANKS.index(card[0]) + 2
        suits[card[1]].append(rank)
        counts[rank] += 1
    ranks = sorted(counts, reverse=True)
    flush = next((sorted(suit, reverse=True) for suit in suits.values() if len(suit) >= 5), [])
    if flush and (high := straight_high(flush)):
        return (8, high)
    quads = [rank for rank in ranks if counts[rank] == 4]
    if quads:
        return (7, quads[0], next(rank for rank in ranks if rank != quads[0]))
    trips = [rank for rank in ranks if counts[rank] >= 3]
    pairs = [rank for rank in ranks if counts[rank] >= 2]
    if trips and (others := [rank for rank in pairs if rank != trips[0]]):
        return (6, trips[0], others[0])
    if flush:
        return (5, *flush[:5])
    if high := straight_high(ranks):
        return (4, high)
    if trips:
        return (3, trips[0], *[rank for rank in ranks if rank != trips[0]][:2])
    if len(pairs) >= 2:
        return (2, *pairs[:2], next(rank for rank in ranks if rank not in pairs[:2]))
    if pairs:
        return (1, pairs[0], *[rank for rank in ranks if rank != pairs[0]][:3])
    return (0, *ranks[:5])


def river_ranks(hole, board, variant):
    """Hero rank and compatible opponent ranks for two-card final streets."""
    if variant == "nlhe":
        remaining = sorted(set(DECK).difference(hole, board))
        return (rank_hand((*board, *hole)),
                (rank_hand((*board, *cards)) for cards in combinations(remaining, 2)))
    short = variant == "short_deck"
    hole, board = parse_many(hole), parse_many(board)
    known = set(hole + board)
    remaining = [card for card in full_deck(short) if card not in known]
    return (evaluate(board + hole, short),
            (evaluate((*board, *cards), short) for cards in combinations(remaining, 2)))


def final_street(state):
    return state.street == "river2" or (
        state.street == "river"
        and (getattr(state, "variant", "nlhe") != "red_river" or state.board[4][1] not in "dh")
    )


def river_class(hole, board, variant="nlhe"):
    """Classify against every compatible hand in the fallback's random range."""
    hero, ranks = river_ranks(hole, board, variant)
    outcome = 0
    for other in ranks:
        comparison = (hero > other) - (hero < other)
        if comparison == 0 or (outcome and outcome != comparison):
            return 0
        outcome = comparison
    return outcome


def choose_size(pot, sizes, hand_class, stats, prior_weight=1, trace=None):
    best_size, best_ev = 0, 0.0
    for size in sorted(sizes):
        folds, observations, extra_value = stats.get(size, (0, 0, 0))
        prior = 0.30 + 0.20 * (size / pot - 0.50)
        denominator = observations + prior_weight
        p_fold = (folds + prior_weight * prior) / denominator
        if hand_class == 1:
            ev = (1 - p_fold) * size + extra_value / denominator
        else:
            ev = p_fold * pot - (1 - p_fold) * size
        if trace is not None:
            trace.append([size, round(ev, 1), observations])
        if ev > best_ev:
            best_size, best_ev = size, ev
    return best_size


def river_holdings(hole, board, turn_actions, variant="nlhe"):
    hero, ranks = river_ranks(hole, board, variant)
    distribution = Counter(ranks)
    total = sum(distribution.values())
    cumulative = 0
    holdings = []
    pressure = turn_actions.count("raise") + turn_actions.count("bet")
    called = "call" in turn_actions
    for rank, count in sorted(distribution.items()):
        percentile = (cumulative + count / 2) / total
        cumulative += count
        weight = count * (0.35 + percentile) ** min(3, pressure + int(called))
        showdown = (1 + (hero > rank) - (hero < rank)) / 2
        holdings.append((percentile, weight, showdown))

    return holdings, hero, max(distribution)


def range_size(hole, board, pot, sizes, turn_actions, stats, prior_weight, value_only=False, trace=None, increment=1,
               variant="nlhe"):
    """Estimate incremental EV against a weighted range of river holdings."""
    holdings, hero, best_opponent = river_holdings(hole, board, turn_actions, variant)
    weight_sum = sum(weight for _, weight, _ in holdings)
    check_ev = sum(weight * showdown * pot for _, weight, showdown in holdings) / weight_sum
    if trace is not None:
        trace.append([0, round(check_ev, 1), 0])
    unbeatable = hero > best_opponent
    never_loses = hero >= best_opponent
    if value_only and check_ev < 0.60 * pot:
        return 0, int(unbeatable)
    best_size, best_ev = 0, check_ev + 0.025 * pot
    for size in sizes:
        ratio = size / pot
        key = Fraction(size, pot)
        observed = stats.get(sizing_arm(size, pot, increment), stats.get(key, (0, 0, 0, 0)))
        folds, observations, _, raises = (*observed, 0)[:4]
        cutoff = 0.37 + 0.22 * min(1.25, ratio)
        outcomes = []
        for percentile, weight, showdown in holdings:
            fold = min(0.97, max(0.03, 0.5 + 2.1 * (cutoff - percentile)))
            outcomes.append((weight, showdown, fold, percentile))
        model_fold = sum(weight * fold for weight, _, fold, _ in outcomes) / weight_sum
        # Preserve the stronger calling range while shrinking observed fold rates.
        strength = max(8, prior_weight)
        fold_target = (folds + strength * model_fold) / (observations + strength)
        shift = fold_target - model_fold
        ev = 0.0
        for weight, showdown, fold, percentile in outcomes:
            fold = min(1, max(0, fold + shift))
            prior_raise = 0.20 if percentile > 0.94 else 0.025
            raise_probability = (raises + strength * prior_raise) / (observations - folds + strength)
            call_ev = showdown * (pot + 2 * size) - size
            raise_ev = call_ev if never_loses else -size
            ev += weight * (fold * pot + (1 - fold) *
                            ((1 - raise_probability) * call_ev + raise_probability * raise_ev))
        ev /= weight_sum
        if trace is not None:
            trace.append([size, round(ev, 1), observations])
        if ev > best_ev:
            best_size, best_ev = size, ev
    return best_size, int(unbeatable) if unbeatable else (2 if never_loses else 0)


def shove_arm(size, pot):
    return round(2 * log2(size / pot))


def river_bet_forecast(holdings, pot, size, observed, committed, target):
    """Return chip EV, probability of reaching the target, and winning calls."""
    # Stronger holdings continue first. Reads shrink toward a size-aware prior.
    folds, responses = observed
    prior = min(0.92, 0.37 + 0.22 * min(2.5, size / pot))
    fold_fraction = (folds + 12 * prior) / (responses + 12) if size else 0
    weight_sum = sum(weight for _, weight, _ in holdings)
    fold_weight = fold_fraction * weight_sum
    ev = reaches = winning_calls = 0.0
    for _, weight, share in holdings:
        folded = min(weight, fold_weight)
        fold_weight -= folded
        called = weight - folded
        payout = share * (pot + 2 * size) - size
        ev += folded * pot + called * payout
        reaches += folded * (pot - committed >= target)
        reaches += called * (int(share * (pot + 2 * size)) - size - committed >= target)
        winning_calls += called * (share == 1)
    return ev / weight_sum, reaches / weight_sum, winning_calls / weight_sum


def prize_forecast(target, buyin, cover, opportunities, rebuys_available):
    """Approximate qualification under a finite number of future stack-in chances."""
    @lru_cache(maxsize=None)
    def chance(net, stack, remaining, rebuy_available):
        if net >= target:
            return 1.0
        if not remaining:
            return 0.0
        if stack <= 0:
            if not rebuy_available:
                return 0.0
            stack, rebuy_available = buyin, rebuy_available - 1
        wait = chance(net, stack, remaining - 1, rebuy_available)
        # Future coverage and opportunity rates are scenario priors.
        swing = 0.0
        for opponent_stack in (buyin, cover):
            risk = min(stack, opponent_stack)
            swing += 0.5 * (0.55 * chance(net + risk, stack + risk, remaining - 1, rebuy_available)
                            + 0.45 * chance(net - risk, stack - risk, remaining - 1, rebuy_available))
        return 0.65 * wait + 0.35 * max(wait, swing)

    return lambda net, stack: chance(net, stack, opportunities, rebuys_available)


def starting_score(hole):
    high, low = sorted((RANKS.index(card[0]) + 2 for card in hole), reverse=True)
    if high == low:
        return 9 + 0.60 * high
    return high * 0.65 + low * 0.30 + (hole[0][1] == hole[1][1]) * 1.5 - min(3, high-low) * 0.45


@lru_cache(maxsize=4096)
def straight_out_ranks(mask):
    missing = 0
    for window in (0b111100 | (1 << 14), *(31 << low for low in range(2, 11))):
        gap = window & ~mask
        if gap.bit_count() == 1:
            missing |= gap
    return missing.bit_count()


def pineapple_keep(holding, flop):
    """Approximate a flop discard when simulating an unseen three-card hand."""
    def score(pair):
        cards = flop + pair
        value = evaluate(cards)
        if value >> 20 >= 4:
            return value
        ranks = sum(1 << rank for rank in {card >> 2 for card in cards})
        flush_outs = max(sum(card & 3 == suit for card in cards) for suit in range(4))
        draw = 0
        if flush_outs == 4:
            draw += 1.15 if pair[0] & 3 == pair[1] & 3 else 0.8
        draw += 0.38 * min(2, straight_out_ranks(ranks))
        return value + (1 << 20) * draw

    return max(combinations(holding, 2), key=score)


def variant_start_score(holding, short):
    """Relative strength for weighting an opponent's preflop action."""
    def pair_score(pair):
        first, second = pair
        high, low = sorted((first >> 2, second >> 2), reverse=True)
        if high == low:
            return 9 + 0.60 * high
        gap = min(high - low, low - 5) if short and high == 14 else high - low
        return high * 0.65 + low * 0.30 + (first & 3 == second & 3) * 1.5 - min(3, gap) * 0.45

    if len(holding) == 4:
        # A playable second pair of cards matters in Omaha. Score disjoint
        # pairs so one ace or suited card cannot get credit twice.
        splits = [(pair_score((holding[0], holding[i])),
                   pair_score(tuple(card for j, card in enumerate(holding) if j not in (0, i))))
                  for i in range(1, 4)]
        return max(max(a, b) + 0.55 * min(a, b) for a, b in splits) / 1.55
    return max(pair_score(pair) for pair in combinations(holding, 2))


def variant_equity(state, heroes, dead=(), conditioned=False, stack_in=None, call_ratio=0.0):
    """Estimate each candidate's pot share on the same deals."""
    variant = state.variant
    short = variant == "short_deck"
    omaha = variant == "plo"
    pineapple = variant == "crazy_pineapple"
    value = evaluate_omaha if omaha else lambda hole, board: evaluate(board + hole, short)
    known = set(parse_many((*state.hole, *state.board, *dead)))
    deck = [card for card in full_deck(short) if card not in known]
    heroes = [tuple(parse_many(cards)) for cards in heroes]
    board = tuple(parse_many(state.board))
    active = [p.seat for p in state.active_opponents]
    hole_count = 4 if omaha else 3 if pineapple else 2
    missing = max(0, 5 - len(board))
    # Reserve an extra card before dealing opponents, even in trials that end
    # on a black first river. It is an unseen burn in those trials.
    extra = variant == "red_river" and (missing > 0 or len(board) == 5 and is_red(board[4]))
    rng = Random(variant + ":" + "".join((*state.hole, *state.board)))
    # Price a deep overbet against the strong range that would call it: bias each
    # continuing opponent toward the best of several hands on the current board
    # (research-proposal-8 Day 2 hand 16525).
    tighten = call_ratio >= 1.5 and bool(board)
    call_draws = min(6, 1 + round(log2(call_ratio))) if tighten else 1
    trials = (112 if conditioned else 176) if omaha else (224 if conditioned else 352)
    totals = [0.0] * len(heroes)
    preflop, postflop = Counter(), {}
    visible = {"flop": 3, "turn": 4, "river": 5, "river2": 6}
    if conditioned:
        for action in state.history:
            seat, street = field(action, "seat"), field(action, "street")
            kind = field(action, "action")
            if seat not in active or kind not in ("call", "raise", "bet", "all_in"):
                continue
            pressure = 1 if kind == "call" else 2
            if street == "preflop":
                preflop[seat] += pressure
            elif visible.get(street, 0) and visible[street] <= len(board):
                postflop[seat] = (visible[street], pressure)

    for _ in range(trials):
        runout = rng.sample(deck, missing + extra)
        full_board = board + tuple(runout[:missing])
        if extra and is_red(full_board[4]):
            full_board += (runout[-1],)
        remaining = [card for card in deck if card not in runout]
        flop = full_board[:3]
        opponents = []
        for seat in active:
            prior = min(4, preflop[seat])
            street_length, pressure = postflop.get(seat, (0, 0))
            selection = (2 if stack_in == "call" else 3) if stack_in and not board else 1
            for attempt in range(3 if prior or pressure else 1):
                holding = tuple(rng.sample(remaining, hole_count))
                if selection > 1:
                    holding = max((holding, *(tuple(rng.sample(remaining, hole_count))
                                              for _ in range(selection - 1))),
                                  key=lambda cards: variant_start_score(cards, short))
                kept = pineapple_keep(holding, flop) if pineapple else holding
                miss = (max(0, 2 - (value(kept, board[:street_length]) >> 20))
                        if pressure else 0)
                weak = max(0, 14 - variant_start_score(holding, short)) if prior else 0
                weight = 1 / (1 + 0.10 * prior * weak + 0.5 * pressure * miss)
                if weight == 1 or rng.random() <= weight or attempt == 2:
                    break
            if tighten:
                holding = max((holding, *(tuple(rng.sample(remaining, hole_count))
                                          for _ in range(call_draws - 1))),
                              key=lambda cards: value(pineapple_keep(cards, board) if pineapple else cards, board))
                kept = pineapple_keep(holding, flop) if pineapple else holding
            for card in holding:
                remaining.remove(card)
            opponents.append(value(kept, full_board))
        best = max(opponents, default=-1)
        share = 1 / (1 + opponents.count(best))
        for index, holding in enumerate(heroes):
            kept = pineapple_keep(holding, flop) if len(holding) == 3 else holding
            mine = value(kept, full_board)
            if mine >= best:
                totals[index] += share if mine == best else 1
    return [total / trials for total in totals]


def reference_preflop(state, count, own_bet, call_cost, trace=None):
    blind = state.big_blind
    first = state.button if len(state.players) == 2 else state.button + 3
    behind = sum(
        (i - first) % len(state.players) > (state.me - first) % len(state.players)
        for i, player in enumerate(state.players)
        if i != state.me and field(player, "team_id") is not None
        and not field(player, "folded", False) and not field(player, "all_in", False)
    )
    raises = sum(field(a, "street") == "preflop" and field(a, "action") in ("raise", "bet", "all_in")
                 for a in state.history)
    effective = min(state.my_stack, max(
        (field(p, "stack", 0) + field(p, "bet", 0) for i, p in enumerate(state.players)
         if i != state.me and not field(p, "folded", False)), default=0))
    score = starting_score(state.hole)
    limit = 12 + 0.42 * behind + min(2, raises) * 1.25 + (effective < 15 * blind) * 0.75
    if raises:
        limit += min(2, max(0, call_cost / blind - 2) * 0.20)
    settings = getattr(state, "parameters", None) or {}
    bb = (state.button + (1 if len(state.players) == 2 else 2)) % len(state.players)
    discount = 1.5 if raises else 2.0
    discount += 0.5 if count > 1 and effective >= 20 * blind else 0
    if settings.get("calibrated_preflop", True) and state.me == bb and raises == 1:
        # Fixed score buckets calibrated on the 1,326 equally weighted combinations.
        price = call_cost / blind
        odds = call_cost / max(1, state.pot + call_cost)
        defend = 7.2 + 1.15 * min(4, max(0, price - 1)) + 6 * max(0, odds - 0.25)
        defend += 0.45 * behind + 0.75 * (effective < 12 * blind)
        limit = max(12.05, defend + 2.0)
        discount = limit - defend
        if trace is not None:
            trace.update(defend=round(defend, 2), reraise=round(limit, 2))
    if state.can_raise and score >= limit:
        target = (own_bet + call_cost + round(state.current_bet * 2)
                  if raises else round(2.5 * blind + max(0, state.pot - 1.5 * blind) * 0.65))
        target = min(state.max_raise_to, max(state.min_raise_to, target))
        if trace is not None:
            trace["to"] = target
        return Raise(target)
    if state.can_check:
        return Check()
    if "call" in state.legal and score >= limit - discount:
        return Call()
    return Fold()


def conditioned_equity(state, stack_in=None, call_ratio=0.0):
    """Sample disjoint opponent holdings using public action and board weights.

    ``call_ratio`` (raise-to / pot) models how a caller selects hands against a
    large wager: when pricing a deep overbet postflop, the opponents who
    actually continue hold hands that connect with the board, so hero's equity
    against the *calling* range is far below equity against the wide field
    (research-proposal-8 Day 2 hand 16525).
    """
    active = [i for i, p in enumerate(state.players) if i != state.me
              and field(p, "team_id") is not None and not field(p, "folded", False)]
    pressure = defaultdict(lambda: [0, 0])
    street_actions = defaultdict(list)
    use_streets = (getattr(state, "parameters", None) or {}).get("street_range_weights", True)
    visible_cards = {"flop": 3, "turn": 4, "river": 5}
    street_bets = Counter()
    previous_street = None
    running_pot = 0
    for action in state.history:
        seat = field(action, "seat")
        kind = field(action, "action")
        street = field(action, "street")
        if street != previous_street:
            street_bets.clear()
            previous_street = street
        amount = field(action, "amount", 0) or 0
        pot_before = field(action, "pot_before")
        if pot_before is None:
            pot_before = running_pot
            if kind in ("raise", "bet", "all_in"):
                amount = max(0, amount - street_bets[seat])
        if kind in ("raise", "bet", "all_in", "call", "small_blind", "big_blind"):
            street_bets[seat] += amount
            running_pot = pot_before + amount
        if kind not in ("raise", "bet", "all_in", "call"):
            continue
        if street == "preflop":
            pressure[seat][0] += 2 if kind != "call" else 1
        else:
            pressure[seat][1] += 2 if kind != "call" else 1
            visible = visible_cards.get(street)
            if visible and visible <= len(state.board):
                ratio = min(2, max(0, amount / pot_before)) if amount and pot_before else 0.65
                street_actions[seat].append((tuple(state.board[:visible]),
                                              (2 if kind != "call" else 1) * (0.5 + ratio)))
    deck = sorted(set(DECK).difference(state.hole, state.board))
    rng = Random("".join((*state.hole, *state.board)))
    missing = 5 - len(state.board)
    # Price a deep overbet against the strong range that would call it: bias each
    # continuing opponent toward the best of several hands on the current board.
    tighten = call_ratio >= 1.5 and bool(state.board)
    call_draws = min(6, 1 + round(log2(call_ratio))) if tighten else 1
    share = 0
    for _ in range(64):
        remaining = deck.copy()
        holdings = []
        for seat in active:
            preflop, postflop = pressure[seat]
            # Resample more aggressively after multiple bets or calls.
            for attempt in range(5):
                cards = rng.sample(remaining, 2)
                if stack_in and not state.board:
                    # A player calling an oversized raise is selected more
                    # strongly than a player initiating one.
                    draws = 2 if stack_in == "call" else 3
                    draws += int(preflop >= 4)
                    cards = max((cards, *(rng.sample(remaining, 2) for _ in range(draws - 1))),
                                key=starting_score)
                start = starting_score(cards)
                if use_streets:
                    penalty = sum(weight * max(0, 2 - rank_hand((*board, *cards))[0])
                                  for board, weight in street_actions[seat])
                else:
                    made = rank_hand((*state.board, *cards))[0] if postflop else 0
                    penalty = postflop * max(0, 2 - made)
                weight = 1 / (1 + 0.10 * preflop * max(0, 14 - start) + 0.45 * penalty)
                if rng.random() <= weight or attempt == 4:
                    break
            if tighten:
                partial = tuple(state.board)
                cards = max((cards, *(rng.sample(remaining, 2) for _ in range(call_draws - 1))),
                            key=lambda hand: rank_hand((*partial, *hand)))
            holdings.append(cards)
            for card in cards:
                remaining.remove(card)
        board = (*state.board, *rng.sample(remaining, missing))
        hero = rank_hand((*state.hole, *board))
        opponents = [rank_hand((*cards, *board)) for cards in holdings]
        if opponents and hero >= max(opponents):
            share += 1 / (1 + opponents.count(hero))
    return share / 64


class MyBot(Bot):
    def __init__(self):
        self.on_round_start(None)

    def on_round_start(self, info):
        self.round_buyin = field(info, "starting_stack", 10000)
        self.rebuys_available = field(info, "max_rebuys", 50)
        self.reads = {}
        self.shove_reads = {}
        self.pending_shove_read = None
        self.steal_reads = defaultdict(Counter)
        self.steal_spent = 0
        self.pending = None
        self.pending_steal = None
        self.geometric_turn = False
        self.geometric_seat = None
        self.extra_call = 0
        self.log_detail = None
        self.log_hand = None
        self.log_seat = None
        self.log_mode = "off"
        # Decision-neutral accounting of the opt-in aggressive presets so the team
        # can quantify how much chip EV a stack-in preset pays before adopting it
        # (research-proposal-6: keep chip EV visible; record stack-in activity).
        self.stack_in = Counter()
        self.hands_seen = 0
        self.jam_pending = False
        self.discarded = ()
        self.variant_strengths = {}

    def on_hand_start(self, state):
        self.pending_shove_read = None
        self.pending = None
        self.pending_steal = None
        self.geometric_turn = False
        self.geometric_seat = None
        self.extra_call = 0
        self.jam_pending = False
        self.discarded = ()
        self.hands_seen = getattr(self, "hands_seen", 0) + 1

    def get_discard(self, state):
        candidates = [tuple(state.hole[:i] + state.hole[i + 1:]) for i in range(len(state.hole))]
        strengths = variant_equity(state, candidates, conditioned=True)
        index = max(range(len(candidates)), key=strengths.__getitem__)
        self.discarded = (state.hole[index],)
        return Discard(state.hole[index])

    def strength(self, state, *, conditioned=False, stack_in=None, call_ratio=0.0, iterations=500):
        if getattr(state, "variant", "nlhe") == "nlhe":
            if conditioned:
                extra = {"call_ratio": call_ratio} if call_ratio else {}
                if stack_in:
                    return conditioned_equity(state, stack_in=stack_in, **extra)
                return conditioned_equity(state, **extra)
            return equity(state.hole, state.board, len(state.active_opponents), state.variant, iterations=iterations)
        key = (conditioned, stack_in, call_ratio)
        if key not in self.variant_strengths:
            self.variant_strengths[key] = variant_equity(
                state, [state.hole], self.discarded, conditioned, stack_in, call_ratio,
            )[0]
        return self.variant_strengths[key]

    def get_action(self, state):
        settings = getattr(state, "parameters", None) or {}
        mode = settings.get("river_policy", "off")
        logging = settings.get("bot_logging", "compact")
        start = perf_counter()
        self.last_raise_to = None
        self.variant_strengths.clear()
        self.log_detail = {} if logging != "off" else None
        self.log_hand = getattr(state, "hand_number", None)
        self.log_mode = logging
        self.log_seat = state.me
        try:
            if settings.get("strategy", LIVE_PARAMETERS["strategy"]["default"]) == "threshold":
                action, policy = self.threshold_action(state, settings), "threshold"
            else:
                action = self.river_action(state, mode, settings) if mode != "off" else None
                policy = mode if action is not None else "reference" if settings.get("reference_policy") else "baseline"
                if action is None and settings.get("geometric_value"):
                    action = self.geometric_action(state)
                    if action is not None:
                        policy = "geometric_value"
                if action is None:
                    action = self.baseline(state)
                    if settings.get("selective_steal"):
                        action = self.steal_action(state, action)
                shove_mode = settings.get("shove_policy", LIVE_PARAMETERS["shove_policy"]["default"])
                if getattr(state, "variant", "nlhe") == "crazy_pineapple":
                    # Day 2 (research-proposal-8): Crazy Pineapple runs ordinary
                    # value betting with the prize/setup overlay disabled. The
                    # temporary check/fold emergency brake is removed; discards
                    # and the matched-risk guard below still apply.
                    shove_mode = "off"
                if shove_mode == "prize_chase":
                    prize_action = self.prize_chase_action(state, action, settings)
                    if prize_action is not None:
                        action, policy = prize_action, shove_mode
                    else:
                        setup = self.deep_pressure(state, action, settings)
                        if setup is not None:
                            action, policy = setup, shove_mode
                elif shove_mode in ("top_three", "deep_top_three"):
                    jam = self.top_three_action(state, action, settings)
                    if jam is None and shove_mode == "deep_top_three":
                        jam = self.deep_pressure(state, action, settings)
                    if jam is not None:
                        action, policy = jam, shove_mode
                elif shove_mode != "off":
                    shove = self.value_shove(state, action, shove_mode, settings.get("chase_target", 0))
                    if shove is not None:
                        action, policy = shove, "shove_" + shove_mode
            guarded = self.matched_risk_guard(state, action, settings)
            if guarded is not action:
                action, policy = guarded, policy + "+guard"
        except Exception as error:
            if logging != "off":
                self.emit_log("error", street=state.street, error=type(error).__name__)
            raise
        if logging != "off":
            name = type(action).__name__.lower()
            record = dict(self.log_detail)
            record.update(
                street=state.street, seat=state.me, seq=len(getattr(state, "history", ())),
                pot=state.pot, due=getattr(state, "to_call", None),
                action=name, policy=policy, ms=round((perf_counter() - start) * 1000, 2),
            )
            if getattr(state, "variant", "nlhe") != "nlhe":
                record["variant"] = state.variant
            if logging == "debug":
                record.update(hole=state.hole, board=state.board,
                              stack=getattr(state, "my_stack", None),
                              bounds=[getattr(state, "min_raise_to", None), getattr(state, "max_raise_to", None)],
                              position=getattr(state, "position", None), mode=mode)
            self.emit_log("decision", **record)
        return action

    def threshold_action(self, state, settings):
        threshold = settings.get("shove_equity", LIVE_PARAMETERS["shove_equity"]["default"])
        opponents = len(state.active_opponents)
        if opponents:
            strength = self.strength(state)
            if self.log_detail is not None:
                self.log_detail.update(eq=round(strength, 3), shove_equity=threshold)
            if strength >= threshold:
                if state.can_raise:
                    if state.variant == "plo":
                        return self.log_raise(state, state.max_raise_to)
                    return AllIn()
                if "call" in state.legal:
                    return Call()
        return Check() if state.can_check else Fold()

    def value_shove(self, state, action, mode, target):
        variant = getattr(state, "variant", "nlhe")
        if (variant in ("plo", "crazy_pineapple") or not final_street(state)
                or not state.can_check or not state.can_raise
                or state.current_bet or len(state.active_opponents) != 1 or not state.pot):
            return None
        order = lambda seat: (seat - state.button - 1) % len(state.players)
        last = state.history[-1] if state.history else None
        seat = field(last, "seat")
        if (seat is None or seat == state.me or field(last, "street") != state.street or field(last, "action") != "check"
                or order(state.me) <= order(seat)):
            return None
        opponent = state.players[seat]
        team = field(opponent, "team_id")
        if team is None or field(opponent, "folded") or field(opponent, "all_in"):
            return None
        own = state.players[state.me]
        committed = field(own, "committed", 0)
        minimum = state.min_raise_to
        shove = min(state.max_raise_to, field(opponent, "stack", 0))
        original = self.last_raise_to if isinstance(action, Raise) else 0
        if original:
            self.pending_shove_read = (team, shove_arm(min(original, shove), state.pot),
                                       len(state.history), state.me, seat) if shove else None
        if shove < minimum or original >= shove:
            return None
        previous = "river" if state.street == "river2" else "turn"
        turn_actions = tuple(field(record, "action") for record in state.history
                             if field(record, "seat") == seat and field(record, "street") == previous)
        holdings, hero, best_opponent = river_holdings(state.hole, state.board, turn_actions, variant)
        # The comparison prices calls. Restrict smaller-bet comparisons to
        # strong value and require a chip margin for uncertain response estimates.
        if hero < best_opponent and (mode == "value" or not target):
            return None
        standard = min(shove, max(minimum, round(0.65 * state.pot)))
        sizes = {0, original}
        if standard < shove:
            sizes.add(standard)
        def forecast(size):
            key = (team, shove_arm(size, state.pot)) if size else None
            return river_bet_forecast(holdings, state.pot, size, self.shove_reads.get(key, (0, 0)),
                                      committed, target)
        alternatives = [forecast(size) for size in sizes]
        ev, reach, winning_calls = forecast(shove)
        best_ev = max(result[0] for result in alternatives)
        value = hero >= best_opponent and winning_calls >= 0.10 and ev > best_ev + 0.025 * state.pot
        chase = (mode == "chase" and target > max(0, state.pot - committed)
                 and target <= state.pot + shove - committed and winning_calls >= 0.10
                 and reach >= max(result[1] for result in alternatives) + 0.05
                 and ev >= best_ev - state.big_blind)
        if not (value or chase):
            return None
        self.pending = None
        self.pending_shove_read = (team, shove_arm(shove, state.pot), len(state.history), state.me, seat)
        if self.log_detail is not None:
            self.log_detail.update(shove_ev=round(ev, 1), alternate_ev=round(best_ev, 1),
                                   target_probability=round(reach, 3), reason="value" if value else "chase")
        return self.log_raise(state, shove)

    def jam_fold_rate(self, team, arm, prior):
        """Observed jam fold frequency shrunk toward a size/stack-aware prior."""
        folds, count = self.shove_reads.get((team, arm), (0, 0))
        return (folds + 8 * prior) / (count + 8)

    def _commit_net(self, state, seat, add):
        """Heads-up net chips from hand start for committing ``add`` more chips.

        Returns ``(win_net, lose_net, fold_net, matched, vill_in)``. ``matched``
        is the portion of ``add`` actually contested by the opponent; any uncalled
        excess is returned to hero, so it never enters the loss. When part of a
        raise only calls an existing bet, ``vill_in`` (and so the win) is smaller
        than ``add``, which the naive ``pot + 2 * add`` model overstates.
        """
        own = state.players[state.me]
        opp = state.players[seat]
        committed = field(own, "committed", 0)
        own_bet = field(own, "bet", 0)
        opp_bet = field(opp, "bet", 0)
        opp_committed = field(opp, "committed", 0)
        opp_stack = field(opp, "stack", 0)
        vill_in = min(opp_stack, max(0, own_bet + add - opp_bet))
        matched = max(0, min(add, opp_committed + vill_in - committed))
        win_net = state.pot + vill_in - committed
        lose_net = -(committed + matched)
        fold_net = state.pot - committed
        return win_net, lose_net, fold_net, matched, vill_in

    def _action_ev(self, state, action, committed, hand_equity, seat):
        """Approximate net chip EV from hand start of the action we would take."""
        if isinstance(action, Fold):
            return -committed
        to_call = min(getattr(state, "to_call", 0), state.my_stack)
        if isinstance(action, Call):
            return (hand_equity * (state.pot - committed)
                    + (1 - hand_equity) * (-(committed + to_call)))
        if isinstance(action, Raise):
            size = max(0, (self.last_raise_to or 0) - field(state.players[state.me], "bet", 0))
            if size <= 0:
                return hand_equity * state.pot - committed
            win_net, lose_net, fold_net, _, _ = self._commit_net(state, seat, size)
            # A smaller value bet gets called more often than a jam: use a fixed
            # mid prior so the alternative is not credited with jam fold equity.
            return 0.4 * fold_net + 0.6 * (hand_equity * win_net + (1 - hand_equity) * lose_net)
        # Check: see the rest of the hand without adding chips.
        return hand_equity * state.pot - committed

    def _contestable_call(self, state):
        """Break-even share, refund and contestable pot for calling the current bet.

        An opponent wager beyond hero's coverage is refunded at showdown, so the
        displayed pot understates the true call price. Returns
        ``(price, refund, contestable)`` where ``price`` is the break-even equity
        share against the chips hero can actually win back.
        """
        own = state.players[state.me]
        committed = field(own, "committed", 0)
        hero_call = min(getattr(state, "to_call", 0), state.my_stack)
        hero_total = committed + hero_call
        contestable = hero_total + sum(
            min(field(player, "committed", 0), hero_total)
            for i, player in enumerate(state.players) if i != state.me)
        refund = max(0, state.pot + hero_call - contestable)
        price = hero_call / max(1, contestable)
        return price, refund, contestable

    def matched_risk_guard(self, state, action, settings):
        """Universal matched-risk check applied after strategy selection.

        Only ever restricts, so selecting another preset cannot bypass deep-stack
        exposure control (research-proposal-7 item 1):
        - A call is repriced against the contestable pot (refunding an opponent's
          unmatched overbet); a mis-priced call becomes a fold.
        - A deep all-in must clear a real value bar; a weaker one falls back to a
          smaller legal value raise or a fold. Premium value shoves and short or
          mid-stack jams pass through untouched.
        """
        if not settings.get("matched_risk_guard", True) or not isinstance(action, (Call, Raise, AllIn)):
            return action
        players = getattr(state, "players", None)
        blind = getattr(state, "big_blind", 0)
        if not players or not blind or not hasattr(state, "hole") or not hasattr(state, "board"):
            return action
        opponents = [i for i, p in enumerate(players) if i != state.me
                     and field(p, "team_id") is not None and not field(p, "folded", False)]
        if not opponents:
            return action
        own = players[state.me]
        committed = field(own, "committed", 0)
        own_bet = field(own, "bet", 0)

        call_cost = min(getattr(state, "to_call", 0), state.my_stack)
        stack_start = state.my_stack + committed
        cap_bb = settings.get("speculative_risk_bb", LIVE_PARAMETERS["speculative_risk_bb"]["default"])
        fraction = settings.get("speculative_stack_fraction",
                                LIVE_PARAMETERS["speculative_stack_fraction"]["default"])
        cap = cap_bb * blind
        if stack_start >= DEEP_GUARD_STRONG_BB * blind:
            cap = min(cap, int(stack_start * fraction))

        if isinstance(action, Call):
            if not call_cost:
                return action
            price, refund, contestable = self._contestable_call(state)
            facing_all_in = any(field(players[i], "all_in", False) for i in opponents)
            if not refund and not facing_all_in and call_cost < 25 * blind:
                return action
            strength = self.strength(state, conditioned=True, stack_in="call")
            # Requiring equity against all continuing opponents is conservative
            # when some of the pot is contested by fewer players.
            value_bar = DEEP_GUARD_STRONG_VALUE if committed + call_cost > cap else 0
            keep = strength >= max(price + 0.04, value_bar)
            if self.log_detail is not None:
                self.log_detail.update(guard="call", contestable=contestable, refund=refund,
                                       price=round(price, 3), guard_eq=round(strength, 3), risk_cap=cap,
                                       guard_result="call" if keep else "fold")
            return action if keep else Fold()

        raise_to = state.max_raise_to if isinstance(action, AllIn) else action.amount
        hero_after = committed + max(0, raise_to - own_bet)
        biggest = max(field(players[i], "committed", 0) + field(players[i], "stack", 0)
                      for i in opponents)
        downside = min(hero_after, biggest)
        pot_limited = getattr(state, "variant", "nlhe") == "plo"
        is_stack_in = (raise_to == (own_bet + state.my_stack if pot_limited else state.max_raise_to)
                       or hero_after >= biggest)
        if downside < cap and (not is_stack_in or downside < 25 * blind):
            return action
        # Price a deep raise against the range that would actually call it: a
        # large overbet is only continued by strong hands, so require stronger
        # evidence of called value before permitting it (research-proposal-8).
        ratio = raise_to / max(1, state.pot)
        strength = self.strength(state, conditioned=True, stack_in="raise", call_ratio=ratio)
        bar = DEEP_GUARD_STRONG_VALUE if downside >= DEEP_GUARD_STRONG_BB * blind else DEEP_GUARD_VALUE
        if self.log_detail is not None:
            self.log_detail.update(guard="raise", depth_bb=round(downside / blind, 1),
                                   downside=downside, guard_eq=round(strength, 3), value_bar=bar,
                                   risk_cap=cap)
        if strength >= bar:
            if self.log_detail is not None:
                self.log_detail["guard_result"] = "keep"
            return action

        # A rejected candidate must not train the original sizing arm.
        self.pending = self.pending_shove_read = self.pending_steal = None
        self.jam_pending = False
        if self.log_detail is not None:
            self.log_detail["guard_result"] = "downgrade"
        fallback = min(raise_to - 1, own_bet + max(0, cap - committed),
                       own_bet + call_cost + round(0.65 * (state.pot + call_cost)))
        increment = field(getattr(state, "rules", {}), "chip_increment", 1)
        fallback -= fallback % increment
        if strength >= DEEP_GUARD_RAISE and state.can_raise and fallback >= state.min_raise_to:
            return self.log_raise(state, fallback)
        self.last_raise_to = None
        return Check() if state.can_check else Fold()

    def prize_chase_action(self, state, action, settings):
        # Deployed objective is a projected top-six cutoff gap, not the fixed
        # +22,350 inherited from the top-three objective (research-proposal-8).
        target = settings.get("top_six_target", LIVE_PARAMETERS["top_six_target"]["default"])
        if not target:
            target = settings.get("top_three_target", LIVE_PARAMETERS["top_three_target"]["default"])
        if not target or self.pending_steal is not None:
            return None
        opponents = [i for i, p in enumerate(state.players) if i != state.me
                     and field(p, "team_id") is not None and not field(p, "folded", False)]
        if len(opponents) != 1:
            return None
        seat = opponents[0]
        opponent = state.players[seat]
        own = state.players[state.me]
        committed, own_bet = field(own, "committed", 0), field(own, "bet", 0)
        opp_bet = field(opponent, "bet", 0)
        opp_stack = field(opponent, "stack", 0)
        stack_start = state.my_stack + committed
        call = min(state.to_call, state.my_stack)
        facing_jam = bool(call and field(opponent, "all_in", False))
        if not facing_jam and not state.can_raise:
            return None
        jam_to = min(state.max_raise_to, own_bet + state.my_stack, opp_bet + opp_stack)
        if not facing_jam and (jam_to < state.min_raise_to or jam_to <= own_bet + call):
            return None

        buyin = self.round_buyin
        future = prize_forecast(
            target, buyin, max(2 * buyin, opp_stack + opp_bet),
            {"few": 1, "some": 2, "many": 4}.get(settings.get("hands_remaining", LIVE_PARAMETERS["hands_remaining"]["default"]), 4),
            self.rebuys_available,
        )
        strength = self.strength(state, conditioned=True)
        if getattr(state, "variant", "nlhe") != "nlhe":
            # A tournament target can justify a larger bet with real equity.
            # It should never turn an ordinary fold into a deep bluff.
            if facing_jam:
                minimum = self._contestable_call(state)[0] + 0.025
            else:
                minimum = 0.56 if not call else 0.62
            if strength < minimum:
                return None
        called_strength = max(0.0, strength - 0.08)
        team = field(opponent, "team_id")
        # When hero plays the board every call is a chop; no hand can beat it.
        guaranteed_chop = (getattr(state, "variant", "nlhe") == "nlhe" and final_street(state)
                           and len(state.board) >= 5
                           and rank_hand(state.board) == rank_hand((*state.hole, *state.board)))

        def outcomes(add, fold, equity_share):
            win, lose, fold_net, _, _ = self._commit_net(state, seat, add)
            # An opponent shove can exceed our stack. That excess is refunded.
            win -= max(0, opp_bet - own_bet - add)
            if guaranteed_chop:
                # A call splits the pot. Price the actual chop net instead of a
                # coin flip that invents a full-pot win the board makes impossible
                # (research-proposal-8 royal-flush chop fixture).
                return ((fold_net, fold), ((win + lose) / 2, 1 - fold))
            return ((fold_net, fold), (win, (1 - fold) * equity_share),
                    (lose, (1 - fold) * (1 - equity_share)))

        def score(branches):
            return (sum(p * future(net, stack_start + net) for net, p in branches if p),
                    sum(p * net for net, p in branches))

        if isinstance(action, Raise) and self.last_raise_to:
            amount = min(self.last_raise_to, jam_to)
            baseline = outcomes(amount - own_bet, 0.4, called_strength)
        elif isinstance(action, Fold):
            baseline = ((-committed, 1.0),)
        else:
            baseline = outcomes(call, 0, strength)

        baseline_prize, baseline_ev = score(baseline)
        cap = {"3_bb": 3, "10_bb": 10, "25_bb": 25, "uncapped": float("inf")}.get(
            settings.get("prize_risk", LIVE_PARAMETERS["prize_risk"]["default"]), 25) * state.big_blind
        candidates = []
        if facing_jam:
            if "call" in state.legal and isinstance(action, Fold):
                candidates.append((None, None, outcomes(call, 0, strength)))
        else:
            # Compare an effective shove with a large raise that can build a pot.
            large = min(jam_to, max(state.min_raise_to,
                                   own_bet + call + round(1.25 * (state.pot + call))))
            for size in sorted({large, jam_to}):
                if isinstance(action, Raise) and self.last_raise_to == size:
                    continue
                add = size - own_bet
                arm = shove_arm(add, state.pot)
                prior = min(0.75, 0.30 + 0.12 * add / state.pot)
                fold = self.jam_fold_rate(team, arm, prior)
                candidates.append((size, arm, outcomes(add, fold, called_strength)))

        best_key, best = (baseline_prize + 0.005, baseline_ev), None
        for size, arm, branches in candidates:
            prize, chip_ev = score(branches)
            if (prize, chip_ev) > best_key and chip_ev >= baseline_ev - cap:
                best_key, best = (prize, chip_ev), (size, arm)
        if best is None:
            return None
        size, arm = best
        if self.log_detail is not None:
            self.log_detail.update(prize_estimate=round(best_key[0], 4),
                                   baseline_prize=round(baseline_prize, 4),
                                   chip_ev_delta=round(best_key[1] - baseline_ev, 1))
        if size is None:
            return Call()
        self.pending = None
        self.pending_shove_read = (team, arm, len(state.history), state.me, seat)
        return self.log_raise(state, size)

    def deep_pressure(self, state, action, settings):
        """Use ordinary raises to enter and build pots at starting-stack depth."""
        if (not state.can_raise or self.pending is not None or self.pending_steal is not None
                or not 60 <= state.my_stack / state.big_blind <= 110):
            return None
        blind = state.big_blind
        pot = state.pot
        if state.street == "preflop":
            if getattr(state, "variant", "nlhe") != "nlhe":
                return None
            raises = sum(field(record, "action") in ("raise", "bet", "all_in")
                         for record in state.history if field(record, "street") == "preflop")
            ranks = sorted((RANKS.index(card[0]) + 2 for card in state.hole), reverse=True)
            high, low = ranks
            suited = state.hole[0][1] == state.hole[1][1]
            late = (state.button - state.me) % len(state.players) <= 1
            unopened = raises == 0 and state.current_bet == blind and pot == 1.5 * blind
            late_open = late and (starting_score(state.hole) >= 11.5
                                  or high == 14 and (suited or low <= 5))
            premium = (high == low and high >= 12) or ranks == [14, 13]
            if unopened and late_open:
                target = 3 * blind
            elif raises == 1 and len(state.active_opponents) == 1 and premium:
                target = 3 * state.current_bet
            else:
                return None
            reason = "deep_open" if unopened else "deep_three_bet"
        elif (state.street in ("flop", "turn") and state.can_check and not state.current_bet
              and len(state.active_opponents) == 1 and pot >= 8 * blind):
            opponent = next(p for i, p in enumerate(state.players)
                            if i != state.me and field(p, "team_id") is not None
                            and not field(p, "folded", False))
            effective = min(state.my_stack, field(opponent, "stack", 0))
            # Set up a next-street jam of roughly 1.5 pot if called.
            target = min(effective - 1, round((effective - 1.5 * pot) / 4))
            if not 0.55 * pot <= target <= 1.25 * pot or self.strength(state, conditioned=True) < 0.72:
                return None
            reason = "deep_setup"
        else:
            return None
        if not state.min_raise_to <= target <= state.max_raise_to or target <= (self.last_raise_to or 0):
            return None
        if self.log_detail is not None:
            self.log_detail["reason"] = reason
        return self.log_raise(state, target)

    def top_three_action(self, state, action, settings):
        """Opt-in rank-aware stack-in preset (research-proposal-4).

        Adds earlier all-in opportunities only when a double-up (not a normal
        pot win) can reach a manually supplied top-three target, subject to a
        chip-EV risk budget. Retains the opponent-aware river value shove and
        otherwise returns the reference action, so it never gives up more chip
        EV than the selected budget when already in contention.
        """
        target = settings.get("top_three_target", LIVE_PARAMETERS["top_three_target"]["default"]) or 0
        deep_mode = settings.get("shove_policy") == "deep_top_three"
        progress = 0.65 * target if deep_mode else target
        # Retain the current opponent-aware value shove on the river.
        variant = getattr(state, "variant", "nlhe")
        if final_street(state):
            value = self.value_shove(state, action, "value", target)
            if value is not None:
                return value
        if target <= 0:
            return None
        opponents = [i for i, p in enumerate(state.players) if i != state.me
                     and field(p, "team_id") is not None and not field(p, "folded", False)]
        if not opponents:
            return None
        blind = state.big_blind
        own = state.players[state.me]
        committed = field(own, "committed", 0)
        own_bet = field(own, "bet", 0)

        # Facing an all-in: only upgrade a fold to a call when winning reaches
        # the target. Price the call against the actual jam range (chip-EV floor
        # at break-even) and treat the risk budget purely as rank-risk tolerance,
        # i.e. how far below break-even we accept for rank reasons. A larger
        # budget is therefore less selective, not more.
        if state.to_call and any(field(state.players[i], "all_in", False) for i in opponents):
            if deep_mode and len(opponents) != 1:
                return None
            price = state.to_call / max(1, state.pot + state.to_call)
            hand_equity = self.strength(state, conditioned=len(opponents) == 1, iterations=200)
            tolerance = {"chip_ev": 0.0, "moderate": 0.02, "aggressive": 0.05}.get(
                settings.get("risk_budget", LIVE_PARAMETERS["risk_budget"]["default"]), 0.02)
            if deep_mode:
                budget = TOP_THREE_RISK_BB.get(settings.get("risk_budget", LIVE_PARAMETERS["risk_budget"]["default"]), 1.5) * blind
                tolerance = min(tolerance, budget / max(1, state.pot + state.to_call))
            reaches = state.pot - committed >= progress
            if (isinstance(action, Fold) and "call" in state.legal
                    and reaches and hand_equity >= price - tolerance):
                if self.log_detail is not None:
                    self.log_detail.update(reason="top_three_call", eq=round(hand_equity, 3),
                                           price=round(price, 3), tolerance=tolerance)
                return Call()
            if self.log_detail is not None:
                self.log_detail.update(reason="top_three_call_gate", eq=round(hand_equity, 3),
                                       price=round(price, 3), reaches=bool(reaches))
            return None

        if not state.can_raise:
            return None
        # A single contesting opponent only: an all-in third player would create a
        # side pot the heads-up net model does not price (research-proposal-5
        # item 2: require explicit side-pot modeling beyond heads-up postflop).
        if len(opponents) != 1 or field(state.players[opponents[0]], "all_in", False):
            return None
        seat = opponents[0]
        team = field(state.players[seat], "team_id")
        if team is None:
            return None
        opponent = state.players[seat]
        effective = min(state.my_stack, field(opponent, "stack", 0))
        bb_stack = effective / blind
        maximum_depth = 111 if deep_mode else TOP_THREE_MAX_BB
        if not TOP_THREE_MIN_BB <= bb_stack < maximum_depth:
            return None
        if bb_stack >= TOP_THREE_MAX_BB:
            if state.street == "preflop":
                raises = sum(field(record, "action") in ("raise", "bet", "all_in") for record in state.history)
                ranks = sorted((RANKS.index(card[0]) + 2 for card in state.hole), reverse=True)
                if raises < 2 or (variant == "nlhe" and ranks not in ([14, 14], [13, 13])):
                    return None
            elif state.street not in ("flop", "turn") or effective > 1.6 * state.pot:
                return None
        bucket = "short" if bb_stack < 30 else "mid"

        # Reconstruct the matched all-in from the call portion, the increment the
        # opponent actually matches, and any uncalled excess returned to hero.
        # Treating the whole raise as matched overstates the gain when part of it
        # only calls an existing bet (research-proposal-5 item 4).
        jam_to = min(state.max_raise_to, own_bet + state.my_stack,
                     field(opponent, "stack", 0) + field(opponent, "bet", 0))
        if jam_to < state.min_raise_to:
            return None
        win_net, lose_net, fold_net, matched, _ = self._commit_net(state, seat, jam_to - own_bet)
        if not matched or not (win_net >= progress > fold_net):
            return None

        # Hand-quality gate and equity against the continuing range.
        if state.street == "preflop":
            if variant == "nlhe" and starting_score(state.hole) < TOP_THREE_OPEN_SCORE[bucket]:
                return None
            hand_equity = max(0.0, self.strength(state, iterations=200) - 0.06)
            if variant != "nlhe" and hand_equity < (0.55 if bb_stack >= TOP_THREE_MAX_BB else 0.48):
                return None
        else:
            hand_equity = self.strength(state, conditioned=True)
            if hand_equity < TOP_THREE_POSTFLOP_EQ[bucket]:
                return None

        # Fold probability: a size/stack-aware prior shrunk toward observed jams.
        prior = min(0.75, 0.42 + 0.004 * (bb_stack - TOP_THREE_MIN_BB))
        arm = shove_arm(matched, state.pot) if state.pot else 0
        fold = self.jam_fold_rate(team, arm, prior)
        called_ev = hand_equity * win_net + (1 - hand_equity) * lose_net
        shove_ev = fold * fold_net + (1 - fold) * called_ev
        reach = (1 - fold) * hand_equity
        if deep_mode and win_net < target:
            reach *= win_net / target
        if deep_mode and isinstance(action, Raise) and self.last_raise_to:
            alt_win, _, _, _, _ = self._commit_net(state, seat, self.last_raise_to - own_bet)
            if alt_win >= progress:
                alt_reach = 0.6 * hand_equity * min(1, alt_win / target)
                reach -= alt_reach
        # Price the jam against the action we would otherwise take, not against
        # zero absolute hand P&L; the budget bounds the chip-EV we sacrifice.
        alt_ev = self._action_ev(state, action, committed, hand_equity, seat)
        sacrifice = alt_ev - shove_ev
        allowance = TOP_THREE_RISK_BB.get(settings.get("risk_budget", LIVE_PARAMETERS["risk_budget"]["default"]), 1.5) * blind
        min_reach = TOP_THREE_MIN_REACH.get(settings.get("hands_remaining", LIVE_PARAMETERS["hands_remaining"]["default"]), 0.22)
        self.stack_in["candidates"] += 1
        if self.log_detail is not None:
            self.log_detail.update(reason="top_three_jam", bucket=bucket, eq=round(hand_equity, 3),
                                   fold=round(fold, 3), matched=matched, called_ev=round(called_ev, 1),
                                   shove_ev=round(shove_ev, 1), alt_ev=round(alt_ev, 1),
                                   sacrifice=round(sacrifice, 1), reach=round(reach, 3),
                                   rank_gain=round(reach, 3), target=target)
        if reach < min_reach or sacrifice > allowance:
            self.stack_in["rejected"] += 1
            self.stack_in["chip_ev_saved"] += max(0, int(round(sacrifice - allowance)))
            if self.log_detail is not None:
                self.log_detail["jam_gate"] = "reach" if reach < min_reach else "sacrifice"
            return None

        self.pending = None
        self.pending_shove_read = (team, arm, len(state.history), state.me, seat)
        self.jam_pending = True
        self.stack_in["attempts"] += 1
        self.stack_in["matched_chips"] += matched
        self.stack_in["chip_ev_paid"] += max(0, int(round(sacrifice)))
        if self.log_detail is not None:
            self.log_detail["jam_gate"] = "pass"
        return self.log_raise(state, jam_to)

    def geometric_action(self, state):
        final = final_street(state)
        if (state.street != "turn" and not final) or not state.can_check or not state.can_raise:
            return None
        if final and not self.geometric_turn:
            return None
        active = [i for i, p in enumerate(state.players) if i != state.me
                  and field(p, "team_id") is not None and not field(p, "folded", False)]
        if len(active) != 1:
            return None
        seat = active[0]
        order = lambda i: (i - state.button - 1) % len(state.players)
        if order(state.me) <= order(seat) or not state.history:
            return None
        last = state.history[-1]
        if (field(last, "action") != "check" or field(last, "street") != state.street
                or field(last, "seat") != seat):
            return None
        if state.street == "turn" and any(field(a, "action") in ("raise", "bet", "all_in")
                                           for a in state.history if field(a, "street") == "flop"):
            return None
        effective = min(state.my_stack, field(state.players[seat], "stack", 0))
        own_bet = field(state.players[state.me], "bet", 0)
        ceiling = min(effective, state.max_raise_to - own_bet)
        floor = state.min_raise_to - own_bet
        strength = self.strength(state, conditioned=True)
        if final:
            if strength < 0.88 or not floor <= ceiling <= 1.5 * state.pot:
                return Check()
            # Invalidate the plan when the line materially changed: the turn was
            # reraised or a different opponent is now in the hand.
            intervening = ("turn", "river") if state.street == "river2" else ("turn",)
            if self.geometric_seat != seat or any(
                    field(a, "street") in intervening and field(a, "seat") == seat
                    and field(a, "action") in ("raise", "bet", "all_in")
                    for a in state.history):
                return None
            size = ceiling
        else:
            increment = field(state.rules, "chip_increment", 1)
            sizes = geometric_sizes(state.pot, effective, floor, ceiling, increment)
            # Reject geometries whose turn price exceeds the tested maximum ratio
            # so a shallow pot cannot open for many times the pot.
            sizes = [size for size in sizes if size <= MAX_GEOMETRIC_TURN_RATIO * state.pot]
            if strength < 0.82 or not sizes:
                return None
            size = min(sizes, key=lambda bet: abs(bet - 0.65 * state.pot))
            self.geometric_turn = True
            self.geometric_seat = seat
            if self.log_detail is not None:
                self.log_detail["arms"] = sizes
        if self.log_detail is not None:
            self.log_detail["eq"] = round(strength, 3)
        return self.log_raise(state, own_bet + size)

    def steal_action(self, state, action):
        if state.street != "preflop" or not state.can_raise:
            return action
        blind = state.big_blind
        if state.current_bet != blind or state.min_raise_to != 2 * blind:
            return action
        if state.pot != 1.5 * blind:
            return action
        seats = len(state.players)
        sb = state.button if seats == 2 else (state.button + 1) % seats
        bb = (sb + 1) % seats
        opponent = state.players[bb]
        if state.me != sb or len(state.active_opponents) != 1 or field(opponent, "folded", False):
            return action
        own = field(state.players[sb], "bet", 0)
        risk = state.min_raise_to - own
        effective = min(state.my_stack + own, field(opponent, "stack", 0) + blind)
        bucket = "short" if effective < 25 * blind else "deep"
        key = (field(opponent, "team_id"), bucket)
        if key[0] is None or effective < 10 * blind:
            return action
        counts = self.steal_reads[key]
        observations = sum(counts.values())
        # Beta(2, 2) shrinkage and a conservative normal lower bound.
        estimate = (counts["fold"] + 2) / (observations + 4)
        lower = estimate - 1.96 * (estimate * (1-estimate) / (observations + 5)) ** 0.5
        trial = (isinstance(action, Fold) and observations >= 8
                 and lower > risk / (state.pot + risk) + 0.05
                 and self.steal_spent + risk <= 15 * blind
                 and self.pending_steal is None)
        if trial:
            self.steal_spent += risk
            action = self.log_raise(state, state.min_raise_to)
            if self.log_detail is not None:
                self.log_detail.update(reason="selective_steal", fold_lower=round(lower, 3), n=observations)
        if trial or (isinstance(action, Raise) and self.last_raise_to == state.min_raise_to):
            self.pending_steal = (key, len(state.history), sb, bb, trial)
        return action

    def emit_log(self, event, **fields):
        print(dumps({"event": event, "hand": self.log_hand, **fields}, separators=(",", ":"), default=str))

    def baseline(self, state):
        if self.pending is not None and final_street(state) and state.to_call:
            if self.log_detail is not None:
                self.log_detail["reason"] = "facing_river_raise"
            if "call" in state.legal and self.pending[2] in (1, 2):
                self.extra_call = min(state.to_call, state.my_stack)
                return Call()
            return Fold()

        if self.pending_steal is not None and self.pending_steal[3]:
            if state.can_check:
                return Check()
            if state.street == "preflop":
                return Fold()
            price = min(state.to_call, state.my_stack)
            required = price / (state.pot + price)
            if "call" in state.legal and self.strength(state, conditioned=True) >= max(0.65, required + 0.12):
                return Call()
            return Fold()

        n_opponents = len(state.active_opponents)
        if not n_opponents:
            return Check() if state.can_check else Fold()
        own_bet = field(state.players[state.me], "bet", 0)
        call_cost = min(state.to_call, state.my_stack)
        odds = self._contestable_call(state)[0] if call_cost else 0
        if getattr(state, "variant", "nlhe") != "nlhe":
            return self.variant_baseline(state, n_opponents, own_bet, call_cost, odds)
        reference = (getattr(state, "parameters", None) or {}).get("reference_policy", False)
        if reference and state.street == "preflop":
            if self.log_detail is not None:
                self.log_detail["score"] = round(starting_score(state.hole), 2)
            preflop_trace = {}
            action = reference_preflop(state, n_opponents, own_bet, call_cost, preflop_trace)
            self.last_raise_to = preflop_trace.get("to")
            if self.log_detail is not None:
                self.log_detail.update(preflop_trace)
            return action
        strength = (conditioned_equity(state) if reference else
                    equity(state.hole, state.board, n_opponents, state.variant, iterations=500))
        if self.log_detail is not None:
            self.log_detail.update(eq=round(strength, 3), odds=round(odds, 3), opponents=n_opponents)
        if reference:
            threshold = 0.62 if n_opponents == 1 else 0.54
            if state.to_call:
                threshold += 0.11
            if state.can_raise and strength >= threshold:
                fraction = 0.55 if n_opponents == 1 else 0.70
                target = own_bet + call_cost + round(fraction * (state.pot + call_cost))
                return self.log_raise(state, target)
            if state.can_check:
                return Check()
            margin = 0.03 if n_opponents == 1 else 0.07
            return Call() if "call" in state.legal and strength >= odds + margin else Fold()

        if state.can_raise and strength >= max(0.48, 1 / (n_opponents + 1) + 0.20):
            size = max(state.big_blind, round(0.65 * (state.pot + call_cost)))
            target = own_bet + call_cost + size
            return self.log_raise(state, target)
        if state.can_check:
            return Check()
        if "call" in state.legal and strength >= odds + (0.08 if state.street == "preflop" else 0.04):
            return Call()
        return Fold()

    def variant_baseline(self, state, opponents, own_bet, call_cost, odds):
        settings = getattr(state, "parameters", None) or {}
        risk = settings.get("risk_budget", LIVE_PARAMETERS["risk_budget"]["default"])
        cushion = {"aggressive": 0, "moderate": 0.035, "chip_ev": 0.07}.get(risk, 0)
        fair_share = 1 / (opponents + 1)
        preflop = state.street == "preflop"
        facing_raise = state.current_bet > (state.big_blind if preflop else 0)
        strength = self.strength(state, conditioned=facing_raise or settings.get("reference_policy", False))
        if preflop:
            late = (state.button - state.me) % len(state.players) <= 1
            if facing_raise:
                threshold = max(fair_share + 0.13, odds + 0.13)
            else:
                threshold = fair_share + (0.045 if late else 0.08)
        elif facing_raise:
            threshold = max(0.43, fair_share + 0.15, odds + 0.15)
        else:
            threshold = max(0.35, fair_share + 0.09)
        threshold += cushion

        if self.log_detail is not None:
            self.log_detail.update(eq=round(strength, 3), odds=round(odds, 3),
                                   raise_eq=round(threshold, 3), opponents=opponents)
        if state.can_raise and strength >= threshold:
            fraction = 0.85 if facing_raise else 0.75
            if state.variant == "plo" and strength >= threshold + 0.07:
                fraction = 1.0
            size = max(state.big_blind, round(fraction * (state.pot + call_cost)))
            return self.log_raise(state, own_bet + call_cost + size)
        if state.can_check:
            return Check()
        margin = (0.055 if preflop else 0.035) + cushion
        if "call" in state.legal and strength >= odds + margin:
            return Call()
        return Fold()

    def log_raise(self, state, target):
        target = min(state.max_raise_to, max(state.min_raise_to, target))
        self.last_raise_to = target
        if self.log_detail is not None:
            self.log_detail["to"] = target
        return Raise(target)

    def river_action(self, state, mode, settings):
        variant = getattr(state, "variant", "nlhe")
        if variant in ("plo", "crazy_pineapple") or not final_street(state):
            return None
        if self.log_detail is not None and self.log_mode == "debug":
            self.log_detail["river_gate"] = "shape_or_scaling"
        if (not state.can_check or not state.can_raise or state.current_bet
                or len(state.board) < 5 or len(state.hole) != 2
                or (state.pot != 100 and not settings.get("scale_river_sizes", False))):
            return None
        if self.log_mode == "debug":
            self.log_detail["river_gate"] = "players_or_line"
        active = [(seat, player) for seat, player in enumerate(state.players)
                  if player is not None and not field(player, "folded", False)
                  and field(player, "team_id") is not None and seat != state.me]
        if len(active) != 1:
            return None
        seat, opponent = active[0]
        if field(opponent, "all_in", False):
            return None
        table_size = len(state.players)
        order = lambda player_seat: (player_seat - state.button - 1) % table_size
        if order(state.me) <= order(seat):
            return None
        history = tuple(state.history)
        river = [action for action in history if field(action, "street") == state.street]
        if not river or any(field(action, "action") != "check" for action in river):
            return None
        if field(river[-1], "seat") != seat:
            return None

        range_mode = mode in ("range", "range_standard", "range_value")
        own_bet = field(state.players[state.me], "bet", 0)
        increment = field(state.rules, "chip_increment", 1)
        sizes = river_sizes(
            state.pot, state.min_raise_to - own_bet,
            min(state.max_raise_to - own_bet, field(opponent, "stack", 0)),
            increment,
            {"range": "boundary", "range_standard": "standard", "range_value": "standard"}.get(mode, mode),
        )
        if not sizes:
            if self.log_mode == "debug":
                self.log_detail["river_gate"] = "no_legal_sizes"
            return None
        opponent_id = field(opponent, "team_id")
        previous = "river" if state.street == "river2" else "turn"
        turn_line = tuple(
            ("hero" if field(action, "seat") == state.me else "other", field(action, "action"))
            for action in history if field(action, "street") == previous
        )
        prior = settings.get("river_prior_weight", 1)
        trace = [] if getattr(self, "log_mode", "off") == "debug" else None
        if trace is not None:
            self.log_detail.update(arms=sizes, ev=trace, opponent=opponent_id, river_gate="evaluated")
        if range_mode:
            opponent_turn = tuple(field(action, "action") for action in history
                                  if field(action, "street") == previous and field(action, "seat") == seat)
            context = (opponent_id, "range", opponent_turn)
            if variant != "nlhe":
                context += (variant, state.street)
            size, hand_class = range_size(state.hole, state.board, state.pot, sizes,
                                          opponent_turn, self.reads.get(context, {}), prior,
                                          value_only=mode == "range_value", trace=trace, increment=increment,
                                          variant=variant)
            arm = sizing_arm(size, state.pot, increment)
        else:
            hand_class = river_class(state.hole, state.board, variant)
            if not hand_class:
                if trace is not None:
                    self.log_detail["river_gate"] = "mixed_hand"
                return None
            context = (opponent_id, state.pot, hand_class, turn_line)
            if variant != "nlhe":
                context += (variant, state.street)
            size = choose_size(state.pot, sizes, hand_class, self.reads.get(context, {}), prior, trace)
            arm = size
        if not size:
            return Check()
        self.pending = (context, arm, hand_class, len(history), seat, state.me)
        return self.log_raise(state, own_bet + size)

    def record_public_steals(self, result):
        """Bootstrap the steal learner from other players' small-blind opens.

        The bot rarely steals itself, so it could never reach the observation
        gate. Public preflop sequences (an unopened SB open followed by the
        big blind's response) give a clean, card-independent stream of defense
        observations keyed by the defending team.
        """
        history = field(result, "history", ()) or ()
        players = field(result, "players", ()) or ()
        me = field(result, "me", self.log_seat)
        sb_seat = bb_seat = None
        sb_amt = bb_amt = 0
        for action in history:
            kind = field(action, "action")
            if kind == "small_blind":
                sb_seat, sb_amt = field(action, "seat"), field(action, "amount", 0) or 0
            elif kind == "big_blind":
                bb_seat, bb_amt = field(action, "seat"), field(action, "amount", 0) or 0
        if sb_seat is None or bb_seat is None or not bb_amt or me in (sb_seat, bb_seat):
            return
        stack_start = {
            field(p, "seat"): (field(p, "stack", 0) or 0) + (field(p, "committed", 0) or 0)
            - (field(p, "won", 0) or 0)
            for p in players
        }
        team_of = {field(p, "seat"): field(p, "team_id") for p in players}
        for index, action in enumerate(history):
            if field(action, "street") != "preflop":
                return
            kind = field(action, "action")
            if kind in ("raise", "bet", "all_in"):
                # Only a clean SB open into an unopened pot qualifies.
                if field(action, "seat") != sb_seat:
                    return
                response = next((a for a in history[index + 1:]
                                 if field(a, "seat") == bb_seat), None)
                resp_kind = field(response, "action")
                if (response is None or field(response, "street") != "preflop"
                        or resp_kind not in ("fold", "call", "raise", "all_in")
                        or coerced(action) or coerced(response)):
                    return
                team = team_of.get(bb_seat)
                if team is None:
                    return
                effective = min(stack_start.get(sb_seat, 0), stack_start.get(bb_seat, 0))
                bucket = "short" if effective < 25 * bb_amt else "deep"
                self.steal_reads[(team, bucket)][resp_kind] += 1
                if self.log_mode != "off":
                    self.emit_log("steal_observation", opponent=team, response=resp_kind,
                                  bucket=bucket)
                return
            if kind not in ("fold", "check", "small_blind", "big_blind"):
                return

    def on_hand_end(self, result):
        for player in field(result, "players", ()) or ():
            if field(player, "seat") == field(result, "me", self.log_seat) and field(player, "stack") == 0:
                self.rebuys_available = max(0, self.rebuys_available - 1)
        pending, self.pending_shove_read = self.pending_shove_read, None
        if pending is not None:
            team, arm, index, hero, villain = pending
            actions = (field(result, "history", ()) or ())[index:index+2]
            if (len(actions) == 2 and field(actions[0], "seat") == hero
                    and field(actions[0], "action") in ("raise", "bet", "all_in")
                    and field(actions[1], "seat") == villain
                    and not any(coerced(action) for action in actions)):
                response = field(actions[1], "action")
                if response in ("call", "fold", "raise", "all_in"):
                    folds, count = self.shove_reads.get((team, arm), (0, 0))
                    self.shove_reads[team, arm] = (folds + (response == "fold"), count + 1)
                    if self.jam_pending:
                        self.stack_in["called" if response != "fold" else "uncalled"] += 1
        self.jam_pending = False
        # Periodic, decision-neutral summary of the aggressive presets' stack-in
        # activity and the chip EV they paid, so the cost is visible before any
        # adoption decision (research-proposal-6). No effect on play.
        if self.log_mode != "off" and self.hands_seen % 10 == 0 and sum(self.stack_in.values()):
            self.emit_log("stack_in_summary", hands=self.hands_seen, **dict(self.stack_in))
        self.record_public_steals(result)
        if self.pending_steal is not None:
            key, index, hero, villain, trial = self.pending_steal
            self.pending_steal = None
            actions = (field(result, "history", ()) or ())[index:index+2]
            if (len(actions) == 2 and field(actions[0], "seat") == hero
                    and field(actions[0], "action") in ("raise", "bet")
                    and field(actions[1], "seat") == villain
                    and not any(coerced(action) for action in actions)):
                response = field(actions[1], "action")
                if response in ("fold", "call", "raise", "all_in"):
                    self.steal_reads[key][response] += 1
                    if self.log_mode != "off":
                        self.emit_log("steal_response", opponent=key[0], response=response, trial=trial)
        pending, self.pending = self.pending, None
        if self.log_mode != "off":
            history = field(result, "history", ()) or ()
            forced = [i for i, action in enumerate(history)
                      if coerced(action) and field(action, "seat") == self.log_seat]
            if forced:
                self.emit_log("coerced", seq=forced)
        if pending is None:
            return
        context, size, hand_class, start, seat, hero = pending
        actions = list(field(result, "history", ()))[start:]
        if not actions or field(actions[0], "seat") != hero or coerced(actions[0]):
            return
        if field(actions[0], "action") not in ("raise", "bet", "all_in"):
            return
        response = next((action for action in actions[1:] if field(action, "seat") == seat), None)
        action = field(response, "action")
        if action not in ("fold", "call", "raise", "all_in") or coerced(response):
            return
        if self.log_mode != "off":
            self.emit_log("river_response", opponent=context[0], arm=str(size), response=action,
                          extra_call=self.extra_call)
        extra = 0
        if hand_class == 1 and action in ("raise", "all_in"):
            call = next((action for action in actions[2:] if field(action, "seat") == hero), None)
            if field(call, "action") == "call" and not coerced(call):
                # The brief does not specify history amount semantics. Use the
                # actual call cost captured in get_action instead.
                extra = self.extra_call
        stats = self.reads.setdefault(context, {})
        if context[1:2] == ("range",):
            folds, observations, extra_value, raises = stats.get(size, (0, 0, 0, 0))
            stats[size] = (folds + (action == "fold"), observations + 1,
                           extra_value + extra, raises + (action in ("raise", "all_in")))
        else:
            folds, observations, extra_value = stats.get(size, (0, 0, 0))
            stats[size] = (folds + (action == "fold"), observations + 1, extra_value + extra)

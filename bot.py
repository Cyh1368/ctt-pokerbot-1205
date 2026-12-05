from collections import Counter, defaultdict
from itertools import combinations

from pokerbots import Bot, Call, Check, Fold, Raise
from pokerbots.helpers import equity


LIVE_PARAMETERS = {
    "river_policy": {
        "type": "choice", "options": ["off", "standard", "boundary", "control"],
        "default": "off",
    },
    "scale_river_sizes": {"type": "boolean", "default": False},
    "river_prior_weight": {
        "type": "number", "min": 0.1, "max": 20, "default": 1,
    },
}

RANKS = "23456789TJQKA"
DECK = tuple(rank + suit for rank in RANKS for suit in "cdhs")


def field(record, name, default=None):
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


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


def river_class(hole, board):
    """Classify against every compatible hand in the fallback's random range."""
    hero = rank_hand((*board, *hole))
    remaining = set(DECK).difference(hole, board)
    outcome = 0
    for opponent in combinations(sorted(remaining), 2):
        other = rank_hand((*board, *opponent))
        comparison = (hero > other) - (hero < other)
        if comparison == 0 or (outcome and outcome != comparison):
            return 0
        outcome = comparison
    return outcome


def choose_size(pot, sizes, hand_class, stats, prior_weight=1):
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
        if ev > best_ev:
            best_size, best_ev = size, ev
    return best_size


class MyBot(Bot):
    def __init__(self):
        self.on_round_start(None)

    def on_round_start(self, info):
        self.reads = {}
        self.pending = None
        self.extra_call = 0

    def on_hand_start(self, state):
        self.pending = None
        self.extra_call = 0

    def get_action(self, state):
        settings = getattr(state, "parameters", None) or {}
        mode = settings.get("river_policy", "off")
        if mode != "off":
            action = self.river_action(state, mode, settings)
            if action is not None:
                return action
        return self.baseline(state)

    def baseline(self, state):
        if self.pending is not None and state.street == "river" and state.to_call:
            if self.pending[2] == 1 and "call" in state.legal:
                self.extra_call = min(state.to_call, state.my_stack)
                return Call()
            return Fold()

        n_opponents = len(state.active_opponents)
        if not n_opponents:
            return Check() if state.can_check else Fold()
        strength = equity(state.hole, state.board, n_opponents, state.variant, iterations=500)
        own_bet = field(state.players[state.me], "bet", 0)
        call_cost = min(state.to_call, state.my_stack)
        odds = call_cost / max(1, state.pot + call_cost)
        if state.can_raise and strength >= max(0.48, 1 / (n_opponents + 1) + 0.20):
            size = max(state.big_blind, round(0.65 * (state.pot + call_cost)))
            target = own_bet + call_cost + size
            return Raise(min(state.max_raise_to, max(state.min_raise_to, target)))
        if state.can_check:
            return Check()
        if "call" in state.legal and strength >= odds + (0.08 if state.street == "preflop" else 0.04):
            return Call()
        return Fold()

    def river_action(self, state, mode, settings):
        if (state.street != "river" or not state.can_check or not state.can_raise
                or state.current_bet or len(state.board) != 5 or len(state.hole) != 2
                or (state.pot != 100 and not settings.get("scale_river_sizes", False))):
            return None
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
        river = [action for action in history if field(action, "street") == "river"]
        if not river or any(field(action, "action") != "check" for action in river):
            return None
        if field(river[-1], "seat") != seat:
            return None

        own_bet = field(state.players[state.me], "bet", 0)
        sizes = river_sizes(
            state.pot, state.min_raise_to - own_bet,
            min(state.max_raise_to - own_bet, field(opponent, "stack", 0)),
            field(state.rules, "chip_increment", 1), mode,
        )
        if not sizes:
            return None
        hand_class = river_class(state.hole, state.board)
        if not hand_class:
            return None
        opponent_id = field(opponent, "team_id")
        turn_line = tuple(
            ("hero" if field(action, "seat") == state.me else "other", field(action, "action"))
            for action in history if field(action, "street") == "turn"
        )
        context = (opponent_id, state.pot, hand_class, turn_line)
        size = choose_size(state.pot, sizes, hand_class, self.reads.get(context, {}),
                           settings.get("river_prior_weight", 1))
        if not size:
            return Check()
        self.pending = (context, size, hand_class, len(history), seat, state.me)
        return Raise(own_bet + size)

    def on_hand_end(self, result):
        pending, self.pending = self.pending, None
        if pending is None:
            return
        context, size, hand_class, start, seat, hero = pending
        actions = list(field(result, "history", ()))[start:]
        if not actions or field(actions[0], "seat") != hero or field(actions[0], "coerced", False):
            return
        if field(actions[0], "action") not in ("raise", "bet", "all_in"):
            return
        response = next((action for action in actions[1:] if field(action, "seat") == seat), None)
        action = field(response, "action")
        if action not in ("fold", "call", "raise", "all_in") or field(response, "coerced", False):
            return
        extra = 0
        if hand_class == 1 and action in ("raise", "all_in"):
            call = next((action for action in actions[2:] if field(action, "seat") == hero), None)
            if field(call, "action") == "call" and not field(call, "coerced", False):
                # The brief does not specify history amount semantics. Use the
                # actual call cost captured in get_action instead.
                extra = self.extra_call
        stats = self.reads.setdefault(context, {})
        folds, observations, extra_value = stats.get(size, (0, 0, 0))
        stats[size] = (folds + (action == "fold"), observations + 1, extra_value + extra)

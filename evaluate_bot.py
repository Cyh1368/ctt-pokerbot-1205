"""Standalone heads-up proxy and synthetic controls. Run with python3 evaluate_bot.py."""
import random
import statistics
import sys
import types
import unittest
from collections import Counter
from time import perf_counter
from unittest.mock import patch

import experiment


class Action:
    def __init__(self, amount=0):
        self.amount = amount


def load_bot():
    api = types.ModuleType("pokerbots")
    helpers = types.ModuleType("pokerbots.helpers")
    for name in ("Bot", "Call", "Check", "Fold", "Raise"):
        setattr(api, name, type(name, (Action,), {}))
    helpers.equity = proxy_equity
    with patch.dict(sys.modules, {"pokerbots": api, "pokerbots.helpers": helpers}):
        import bot
    return bot


def proxy_equity(hole, board, n_opponents, variant, iterations):
    # Deterministic, lower precision than the requested official helper.
    deck = sorted(set(bot.DECK).difference(hole, board))
    rng = random.Random("".join((*hole, *board)))
    wins = 0
    for _ in range(32):
        draw = rng.sample(deck, 7 - len(board))
        community = (*board, *draw[2:])
        hero = bot.rank_hand((*hole, *community))
        other = bot.rank_hand((*draw[:2], *community))
        wins += (hero > other) + 0.5 * (hero == other)
    return wins / 32


bot = load_bot()


class RiverTests(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(bot.river_sizes(100, 1, 101), [50, 51, 75, 100, 101])
        self.assertEqual(bot.river_sizes(103, 50, 100, 5), [50, 55, 75, 100])
        self.assertEqual(bot.river_sizes(100, 50, 50), [50])
        self.assertEqual(len(bot.river_sizes(100, 1, 101, mode="control")), 5)

    def test_check_and_classes(self):
        self.assertEqual(bot.choose_size(100, [50, 51], -1, {}), 0)
        self.assertEqual(bot.river_class(["2d", "3h"], ["As", "Ks", "Qs", "Js", "Ts"]), 0)
        self.assertEqual(bot.river_class(["As", "Ks"], ["Qs", "Js", "Ts", "2d", "3h"]), 1)

    def test_dispatch(self):
        player = bot.MyBot()
        state = types.SimpleNamespace(
            street="river", can_check=True, can_raise=True, current_bet=0,
            pot=100, hole=["As", "Ks"], board=["Qs", "Js", "Ts", "2d", "3h"],
            players=[{"team_id": "hero", "stack": 200}, {"team_id": "villain", "stack": 200}],
            me=0, button=0, min_raise_to=1, max_raise_to=200, rules={},
            history=[{"street": "river", "action": "check", "seat": 1}],
            parameters={"river_policy": "boundary"},
        )
        self.assertEqual(player.get_action(state).amount, 101)
        state.button = 1
        with patch.object(player, "baseline", return_value="fallback"):
            self.assertEqual(player.get_action(state), "fallback")
            state.button, state.pot = 0, 200
            self.assertEqual(player.get_action(state), "fallback")

    def test_responses_and_isolation(self):
        player = bot.MyBot()
        for opponent, action, extra in (("a", "raise", 80), ("b", "fold", 0)):
            player.pending = ((opponent,), 101, 1, 0, 1, 0)
            player.extra_call = extra
            player.on_hand_end({"history": [
                {"seat": 0, "action": "raise"}, {"seat": 1, "action": action},
                {"seat": 0, "action": "call"},
            ]})
        self.assertEqual(player.reads, {("a",): {101: (0, 1, 80)}, ("b",): {101: (1, 1, 0)}})
        player.on_round_start(None)
        self.assertEqual(player.reads, {})


def synthetic():
    sizes = {"standard": [50, 75, 100], "boundary": [50, 51, 75, 100, 101],
             "control": bot.river_sizes(100, 1, 101, mode="control")}
    for family_index, family in enumerate(("step", "smooth", "sticky", "rounded", "shift", "curved")):
        scores = {}
        for mode, arms in sizes.items():
            with patch.object(experiment, "SIZES", arms):
                scores[mode] = []
                for i in range(120):
                    rows = experiment.make_match(24000 + 1000 * family_index + i, family)
                    stats, total = {}, 0
                    for outcomes, value, _, _ in rows:
                        bet = bot.choose_size(100, arms, 1 if value else -1, stats)
                        if bet:
                            folded = outcomes[arms.index(bet)]
                            total += (0 if folded else bet) if value else (100 if folded else -bet)
                            folds, n, _ = stats.get(bet, (0, 0, 0))
                            stats[bet] = (folds + folded, n + 1, 0)
                    scores[mode].append(total / len(rows))
        print(family, {mode: round(statistics.mean(values), 3) for mode, values in scores.items()},
              "boundary-control", interval(a-b for a, b in zip(scores["boundary"], scores["control"])))


def interval(values):
    values = list(values)
    return tuple(round(x, 3) for x in (
        statistics.mean(values), 1.96 * statistics.stdev(values) / len(values)**0.5))


class ThresholdOpponent(bot.MyBot):
    def baseline(self, state):
        if state.street == "river":
            if state.can_check:
                return bot.Check()
            strength = proxy_equity(state.hole, state.board, 1, state.variant, 32)
            threshold = 0.35 + (0.20 if 2 * state.to_call > state.pot - state.to_call else 0)
            return bot.Call() if strength >= threshold else bot.Fold()
        return super().baseline(state)


class PassiveOpponent(ThresholdOpponent):
    def baseline(self, state):
        if state.street == "river":
            return super().baseline(state)
        return bot.Check() if state.can_check else bot.Call()


def play(players, modes, deals, hero_seat):
    stacks = [10000, 10000]
    rebuys = [0, 0]
    totals = Counter()
    for hand, cards in enumerate(deals):
        for seat, stack in enumerate(stacks):
            if stack == 0 and rebuys[seat] < 50:
                stacks[seat] = 10000
                rebuys[seat] += 1
        if min(stacks) == 0:
            break
        button = hand % 2
        players_state = [types.SimpleNamespace(team_id=str(seat), stack=stack, bet=0,
                         committed=0, folded=False, all_in=False) for seat, stack in enumerate(stacks)]
        history = []
        overlay = None
        for player in players:
            player.on_hand_start(None)

        def commit(seat, amount):
            player = players_state[seat]
            player.stack -= amount
            player.bet += amount
            player.committed += amount
            player.all_in = player.stack == 0

        commit(button, min(50, stacks[button]))
        commit(1-button, min(100, stacks[1-button]))
        for street, visible in zip(("preflop", "flop", "turn", "river"), (0, 3, 4, 5)):
            if street != "preflop":
                for player in players_state:
                    player.bet = 0
            seat = button if street == "preflop" else 1-button
            last_raise, remaining = 100, 2
            while remaining:
                player, other = players_state[seat], players_state[1-seat]
                current = max(player.bet, other.bet)
                due = current - player.bet
                if player.all_in or (other.all_in and not due):
                    remaining -= 1
                    seat = 1-seat
                    continue
                maximum = min(player.bet + player.stack, other.bet + other.stack)
                minimum = current + last_raise
                can_raise = maximum >= minimum and not other.all_in
                legal = ["check"] if due == 0 else ["call", "fold"]
                if can_raise:
                    legal.append("raise")
                state = types.SimpleNamespace(
                    hole=cards[seat*2:seat*2+2], board=cards[4:4+visible], street=street,
                    variant="holdem", rules={}, me=seat, button=button, players=players_state,
                    pot=sum(p.committed for p in players_state), current_bet=current,
                    to_call=due, min_raise_to=minimum, max_raise_to=maximum, legal=legal,
                    can_check=due == 0, can_raise=can_raise, history=history,
                    my_stack=player.stack, active_opponents=[other], big_blind=100,
                    parameters={"river_policy": modes[seat], "scale_river_sizes": True})
                start = perf_counter()
                action = players[seat].get_action(state)
                elapsed = perf_counter() - start
                name = type(action).__name__.lower()
                assert name in legal and (name != "raise" or minimum <= action.amount <= maximum)
                if seat == hero_seat:
                    totals["decisions"] += 1
                    totals["max_ms"] = max(totals["max_ms"], elapsed * 1000)
                    if players[seat].pending and name == "raise":
                        totals["overlay_bets"] += 1
                        overlay = (state.pot, players[seat].pending[2],
                                   player.committed, other.committed)
                        totals[f"size_{action.amount/state.pot:.2f}"] += 1
                elif street == "river" and players[hero_seat].pending:
                    totals[f"response_{name}"] += 1
                history.append(dict(street=street, seat=seat, action=name))
                remaining -= 1
                if name == "fold":
                    player.folded = True
                    break
                if name == "call":
                    commit(seat, min(due, player.stack))
                if name == "raise":
                    commit(seat, action.amount - player.bet)
                    last_raise = action.amount - current
                    remaining = 1
                seat = 1-seat
            if any(p.folded for p in players_state):
                break
        committed = [p.committed for p in players_state]
        pot = 2 * min(committed)
        stacks = [p.stack + p.committed - pot // 2 for p in players_state]
        ranks = [(-1,) if p.folded else bot.rank_hand((*cards[seat*2:seat*2+2], *cards[4:]))
                 for seat, p in enumerate(players_state)]
        if ranks[0] == ranks[1]:
            stacks = [stack + pot // 2 for stack in stacks]
        else:
            stacks[int(ranks[1] > ranks[0])] += pot
        if overlay is not None:
            pre_bet_pot, hand_class, hero_before, opponent_before = overlay
            if hand_class == 1:
                incremental = max(0, pot // 2 - opponent_before)
            elif players_state[1-hero_seat].folded:
                incremental = pre_bet_pot
            else:
                incremental = -max(0, pot // 2 - hero_before)
            totals["incremental_chips"] += incremental
        for player in players:
            player.on_hand_end({"history": history})
    return [stack - 10000 * (1 + rebuy) for stack, rebuy in zip(stacks, rebuys)], totals


def matches(opponents=(bot.MyBot, ThresholdOpponent, PassiveOpponent)):
    modes = ("off", "standard", "boundary", "control")
    for opponent in opponents:
        results = {mode: [] for mode in modes}
        logs = {mode: Counter() for mode in modes}
        for seed in range(12):
            rng = random.Random(88000 + seed)
            deals = [rng.sample(bot.DECK, 9) for _ in range(50)]
            for mode in modes:
                pair = []
                for seat in (0, 1):
                    players, settings = [opponent(), opponent()], ["off", "off"]
                    players[seat], settings[seat] = bot.MyBot(), mode
                    pnl, counts = play(players, settings, deals, seat)
                    pair.append((pnl[seat], pnl[seat] > pnl[1-seat]))
                    for key, count in counts.items():
                        if key == "max_ms":
                            logs[mode][key] = max(logs[mode][key], count)
                        else:
                            logs[mode][key] += count
                results[mode].append(pair)
        print(opponent.__name__)
        for mode, pairs in results.items():
            net = [sum(item[0] for item in pair) / 2 for pair in pairs]
            baseline = [sum(item[0] for item in pair) / 2 for pair in results["off"]]
            print(mode, "P&L/match", interval(net), "delta", interval(a-b for a,b in zip(net, baseline)),
                  "firsts", sum(item[1] for pair in pairs for item in pair), "/24", dict(logs[mode]))


if __name__ == "__main__":
    if "--test" in sys.argv:
        unittest.main(argv=[sys.argv[0]])
    else:
        synthetic()
        matches()

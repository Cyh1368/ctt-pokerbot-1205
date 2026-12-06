"""Standalone heads-up proxy and synthetic controls. Run with python3 evaluate_bot.py."""
from contextlib import redirect_stdout
import io
import json
import random
import statistics
import sys
import types
import unittest
from collections import Counter
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import experiment


def load_bot():
    sys.path.insert(0, str(Path(__file__).resolve().parent / "pokerbots-starter"))
    import bot

    bot.equity = proxy_equity
    return bot


def proxy_equity(hole, board, n_opponents, variant, iterations):
    # Deterministic, lower precision than the requested official helper.
    deck = sorted(set(bot.DECK).difference(hole, board))
    rng = random.Random("".join((*hole, *board)))
    wins = 0
    for _ in range(32):
        draw = rng.sample(deck, 2 * n_opponents + 5 - len(board))
        community = (*board, *draw[2 * n_opponents:])
        hero = bot.rank_hand((*hole, *community))
        others = [bot.rank_hand((*draw[i:i+2], *community))
                  for i in range(0, 2 * n_opponents, 2)]
        if hero >= max(others):
            wins += 1 / (1 + others.count(hero))
    return wins / 32


bot = load_bot()


class RiverTests(unittest.TestCase):
    def test_live_switch_between_original_and_threshold(self):
        player = bot.MyBot()
        state = types.SimpleNamespace(
            street="preflop", variant="nlhe", me=0, hole=["As", "Ks"], board=[],
            active_opponents=[object()], can_raise=True, can_check=False,
            legal=["fold", "call", "raise"],
            parameters={"bot_logging": "off", "shove_policy": "off", "river_policy": "range"},
        )
        with (patch.object(player, "baseline", return_value=bot.Fold()) as baseline,
              patch.object(player, "river_action", return_value=None) as river,
              patch.object(bot, "equity", return_value=0.20) as estimate):
            self.assertIsInstance(player.get_action(state), bot.Fold)
            state.parameters.update(strategy="threshold")
            self.assertIsInstance(player.get_action(state), bot.AllIn)
            estimate.assert_called_once_with(state.hole, state.board, 1, state.variant, iterations=500)
            state.parameters["shove_equity"] = 0.21
            self.assertIsInstance(player.get_action(state), bot.Fold)
            state.can_check = True
            self.assertIsInstance(player.get_action(state), bot.Check)
            state.can_check, state.can_raise = False, False
            state.legal = ["fold", "call"]
            state.parameters["shove_equity"] = 0.20
            self.assertIsInstance(player.get_action(state), bot.Call)
            self.assertEqual(baseline.call_count, 1)
            self.assertEqual(river.call_count, 1)
            state.parameters["strategy"] = "original"
            self.assertIsInstance(player.get_action(state), bot.Fold)
            self.assertEqual(baseline.call_count, 2)

    def test_value_shove_covers_only_effective_stack_and_tracks_response(self):
        state = types.SimpleNamespace(
            street="river", can_check=True, can_raise=True, current_bet=0, pot=1000, to_call=0, my_stack=4000, variant="nlhe",
            hole=["As", "Ks"], board=["Qs", "Js", "Ts", "2d", "3h"],
            players=[{"team_id": "hero", "stack": 4000, "committed": 500},
                     {"team_id": "villain", "stack": 1000}],
            me=0, button=0, min_raise_to=100, max_raise_to=4000, big_blind=100,
            history=[{"street": "river", "action": "check", "seat": 1}],
            parameters={"bot_logging": "off", "shove_policy": "value"},
        )
        state.active_opponents = state.players[1:]
        player = bot.MyBot()
        self.assertEqual(player.get_action(state).amount, 1000)
        player.on_hand_end({"history": state.history + [
            {"street": "river", "action": "raise", "seat": 0},
            {"street": "river", "action": "call", "seat": 1},
        ]})
        self.assertEqual(player.shove_reads["villain", bot.shove_arm(1000, 1000)], (0, 1))
        player.shove_reads["villain", bot.shove_arm(1000, 1000)] = (100, 100)
        self.assertEqual(player.get_action(state).amount, 650)
        state.parameters.update(shove_policy="off")
        self.assertEqual(player.get_action(state).amount, 650)

    def test_chase_target_requires_larger_bet_and_bounds_ev_cost(self):
        state = types.SimpleNamespace(
            street="river", can_check=True, can_raise=True, current_bet=0, pot=1000, to_call=0, my_stack=4000, variant="nlhe",
            hole=["As", "Ks"], board=["Qs", "Js", "Ts", "2d", "3h"],
            players=[{"team_id": "hero", "stack": 4000, "committed": 500},
                     {"team_id": "villain", "stack": 1000}],
            me=0, button=0, min_raise_to=100, max_raise_to=4000, big_blind=100,
            history=[{"street": "river", "action": "check", "seat": 1}],
            parameters={"bot_logging": "off", "shove_policy": "chase", "chase_target": 1400},
        )
        state.active_opponents = state.players[1:]
        player = bot.MyBot()
        key = ("villain", bot.shove_arm(1000, 1000))
        player.shove_reads[key] = (9, 12)
        self.assertEqual(player.get_action(state).amount, 1000)
        state.parameters["chase_target"] = 1600
        self.assertEqual(player.get_action(state).amount, 650)
        state.parameters["chase_target"] = 1400
        player.shove_reads[key] = (50, 50)
        self.assertEqual(player.get_action(state).amount, 650)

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
            hand_number=42, parameters={"river_policy": "boundary", "bot_logging": "debug", "shove_policy": "off"},
        )
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(player.get_action(state).amount, 101)
            player.on_hand_end({"history": [
                *state.history, {"seat": 0, "action": "raise"}, {"seat": 1, "action": "fold"},
            ]})
        decision, response = map(json.loads, output.getvalue().splitlines())
        self.assertEqual((decision["hand"], decision["to"], decision["arms"][-1]), (42, 101, 101))
        self.assertEqual((response["hand"], response["response"]), (42, "fold"))
        state.parameters["bot_logging"] = "off"
        state.button = 1
        with patch.object(player, "baseline", return_value="fallback"):
            self.assertEqual(player.get_action(state), "fallback")
            state.button, state.pot = 0, 200
            self.assertEqual(player.get_action(state), "fallback")

    def test_range_policy_values_unbeatable_and_checks_board_tie(self):
        size, unbeatable = bot.range_size(
            ["As", "Ks"], ["Qs", "Js", "Ts", "2d", "3h"], 200,
            [100, 150, 200], (), {}, 1,
        )
        self.assertIn(size, (100, 150, 200))
        self.assertEqual(unbeatable, 1)
        size, unbeatable = bot.range_size(
            ["2d", "3h"], ["As", "Ks", "Qs", "Js", "Ts"], 200,
            [100, 150, 200], (), {0.5: (100, 100, 0)}, 1,
        )
        self.assertEqual((size, unbeatable), (100, 2))

    def test_steal_requires_team_specific_reads_and_respects_budget(self):
        player = bot.MyBot()
        state = types.SimpleNamespace(
            street="preflop", can_raise=True, big_blind=100, current_bet=100,
            min_raise_to=200, max_raise_to=10000, pot=150, button=0, me=0,
            my_stack=9950, history=[],
            players=[{"bet": 50}, {"team_id": "bb", "stack": 9900}],
            active_opponents=[1],
        )
        self.assertIsInstance(player.steal_action(state, bot.Fold()), bot.Fold)
        player.steal_reads[("bb", "deep")]["fold"] = 16
        self.assertEqual(player.steal_action(state, bot.Fold()).amount, 200)
        player.on_hand_end({"history": [
            {"seat": 0, "action": "raise"}, {"seat": 1, "action": "call"},
        ]})
        self.assertEqual(player.steal_reads[("bb", "deep")]["call"], 1)
        player.steal_spent = 1500
        self.assertIsInstance(player.steal_action(state, bot.Fold()), bot.Fold)

    def test_geometric_sizes_leave_legal_river_targets(self):
        self.assertEqual(bot.geometric_sizes(1000, 2500, 100, 2500, 5), [250, 500, 700])
        self.assertEqual(bot.geometric_sizes(1000, 300, 100, 300, 5), [])

    def test_blind_calibration_and_pooled_arms(self):
        small = blind_sweep(200, True)
        large = blind_sweep(600, True)
        self.assertEqual(sum(small.values()), 1326)
        self.assertLess(small["fold"], 663)
        self.assertLess(small["fold"], large["fold"])
        self.assertEqual(bot.sizing_arm(201, 400, 1), bot.sizing_arm(301, 600, 1))
        self.assertNotEqual(bot.sizing_arm(2000, 4000, 1), bot.sizing_arm(2001, 4000, 1))

    def test_distinct_boundary_reads_and_guaranteed_chop_continuation(self):
        self.assertNotEqual(bot.Fraction(2000, 4000), bot.Fraction(2001, 4000))
        player = bot.MyBot()
        player.pending = (("villain", "range", ()), bot.Fraction(1, 2), 2, 0, 1, 0)
        state = types.SimpleNamespace(street="river", to_call=300, my_stack=200, legal=["call"])
        self.assertIsInstance(player.baseline(state), bot.Call)
        self.assertEqual(player.extra_call, 200)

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

    def _tt_state(self, street, hole, board, my_stack, opp_stack, committed, opp_allin=False, to_call=0):
        return types.SimpleNamespace(
            street=street, me=0, button=1, big_blind=100, variant="nlhe", rules={},
            hole=list(hole), board=list(board), my_stack=my_stack, can_raise=True, can_check=to_call == 0,
            to_call=to_call, current_bet=100 + to_call, pot=150 + to_call,
            min_raise_to=200, max_raise_to=my_stack + 50, legal=["fold", "call", "raise"],
            history=[{"street": street, "seat": 1, "action": "check"}],
            players=[{"team_id": "hero", "stack": my_stack, "bet": 50, "committed": committed,
                      "folded": False, "all_in": False},
                     {"team_id": "v", "stack": opp_stack, "bet": 100, "committed": 100,
                      "folded": False, "all_in": opp_allin}],
            active_opponents=[1],
        )

    def test_deep_pressure_opens_cutoff_and_sets_up_turn_shove(self):
        player = bot.MyBot()
        state = self._tt_state("preflop", ["As", "3h"], [], 10000, 9900, 0)
        state.button = 1
        state.to_call = 100
        state.history = [{"street": "preflop", "seat": 1, "action": "big_blind"}]
        state.parameters = {"shove_policy": "deep_top_three", "bot_logging": "off"}
        with patch.object(player, "baseline", return_value=bot.Fold()):
            self.assertEqual(player.get_action(state).amount, 300)
            state.parameters["shove_policy"] = "off"
            self.assertIsInstance(player.get_action(state), bot.Fold)

        state.street, state.board = "flop", ["Ad", "7c", "3s"]
        state.pot, state.current_bet, state.to_call = 2000, 0, 0
        state.my_stack = 8000
        state.players[1]["stack"] = 8000
        state.can_check = True
        state.parameters["shove_policy"] = "deep_top_three"
        with (patch.object(bot, "conditioned_equity", return_value=0.8),
              patch.object(player, "baseline", return_value=bot.Check())):
            self.assertEqual(player.get_action(state).amount, 1250)

    def test_deep_premium_commit_can_make_progress_without_reaching_cutoff(self):
        player = bot.MyBot()
        state = self._tt_state("preflop", ["As", "Ah"], [], 9000, 7800, 1000, to_call=1200)
        state.players[0].update(bet=1000)
        state.players[1].update(bet=2200, committed=2200)
        state.pot, state.current_bet = 3200, 2200
        state.min_raise_to, state.max_raise_to = 3400, 10000
        state.history = [{"street": "preflop", "action": "raise", "seat": seat}
                         for seat in (0, 1)]
        params = {"shove_policy": "deep_top_three", "top_three_target": 10772,
                  "risk_budget": "aggressive", "hands_remaining": "few"}
        with patch.object(bot, "equity", return_value=0.85):
            self.assertIsNone(player.top_three_action(state, bot.Call(), dict(params, shove_policy="top_three")))
            self.assertEqual(player.top_three_action(state, bot.Call(), params).amount, 10000)
            state.hole = ["Qs", "Qh"]
            self.assertIsNone(player.top_three_action(state, bot.Call(), params))

    def test_prize_chase_can_take_first_double_up_toward_a_larger_target(self):
        player = bot.MyBot()
        state = self._tt_state("preflop", ["As", "Ah"], [], 9950, 9900, 50)
        state.to_call, state.current_bet = 50, 100
        state.parameters = {"bot_logging": "off"}
        with (patch.object(bot, "conditioned_equity", return_value=0.85),
              patch.object(player, "baseline", return_value=bot.Fold())):
            self.assertEqual(player.get_action(state).amount, 10000)

    def test_prize_forecast_values_both_coverage_and_rebuys(self):
        covered = bot.prize_forecast(22350, 10000, 20000, 1, 0)
        short = bot.prize_forecast(22350, 10000, 10000, 1, 0)
        self.assertGreater(covered(10000, 20000), short(10000, 20000))
        rebought = bot.prize_forecast(1, 10000, 20000, 2, 1)
        busted = bot.prize_forecast(1, 10000, 20000, 2, 0)
        self.assertGreater(rebought(-10000, 0), busted(-10000, 0))

    def test_top_three_preset_is_opt_in_and_rank_gated(self):
        player = bot.MyBot()
        params = {"shove_policy": "top_three", "top_three_target": 1500, "risk_budget": "moderate",
                  "hands_remaining": "some", "bot_logging": "off", "reference_policy": True,
                  "calibrated_preflop": True, "street_range_weights": True}
        short = self._tt_state("preflop", ["As", "Ks"], [], 1950, 1900, 50)
        # A double-up can reach the target but a normal pot win cannot: jam all-in.
        self.assertIsInstance(player.top_three_action(short, bot.Fold(), params), bot.Raise)
        # Already in contention (a normal win reaches): do not force a stack-in.
        self.assertIsNone(player.top_three_action(short, bot.Fold(), dict(params, top_three_target=50)))
        # No target set: preset stays off.
        self.assertIsNone(player.top_three_action(short, bot.Fold(), dict(params, top_three_target=0)))
        # Weak hand: no jam.
        self.assertIsNone(player.top_three_action(self._tt_state("preflop", ["7d", "2c"], [], 1950, 1900, 50),
                                                  bot.Fold(), params))
        # Deep effective stack: keep chip-EV lines, no initiating jam.
        self.assertIsNone(player.top_three_action(self._tt_state("preflop", ["As", "Ks"], [], 9900, 9900, 50),
                                                  bot.Fold(), params))
        # Facing an all-in: upgrade a fold only when winning reaches the target.
        face = self._tt_state("river", ["7c", "7h"], ["Qs", "Jc", "7d", "2h", "3s"],
                              1950, 0, 100, opp_allin=True, to_call=1900)
        face.can_raise = False  # facing a shove you usually cannot re-raise
        face.legal = ["fold", "call"]
        self.assertIsInstance(player.top_three_action(face, bot.Fold(), params), bot.Call)
        self.assertIsNone(player.top_three_action(face, bot.Fold(), dict(params, top_three_target=5000)))

    def test_top_three_jam_model_matches_and_prices(self):
        player = bot.MyBot()
        params = {"shove_policy": "top_three", "top_three_target": 1500, "risk_budget": "moderate",
                  "hands_remaining": "some", "bot_logging": "off", "reference_policy": True,
                  "calibrated_preflop": True, "street_range_weights": True}
        # Matched-chip net: hero faces a 1500 bet, opponent has 500 left. Only the
        # 500 increment is matched; the naive pot + 2*add model would overstate.
        facing = types.SimpleNamespace(
            me=0, pot=2000, players=[{"team_id": "hero", "bet": 500, "committed": 500, "stack": 2000},
                                     {"team_id": "v", "bet": 1500, "committed": 1500, "stack": 500}])
        win, lose, fold, matched, vill = player._commit_net(facing, 1, 2000)
        self.assertEqual((win, lose, fold, matched, vill), (2000, -2000, 1500, 1500, 500))
        # A live opponent plus an all-in third player is a side pot: no initiating jam.
        sidepot = types.SimpleNamespace(
            street="preflop", me=0, button=1, big_blind=100, variant="nlhe", rules={},
            hole=["As", "Ks"], board=[], my_stack=1950, can_raise=True, can_check=False,
            to_call=50, current_bet=100, pot=250, min_raise_to=200, max_raise_to=2000,
            legal=["fold", "call", "raise"], history=[],
            players=[{"team_id": "hero", "stack": 1950, "bet": 50, "committed": 50, "folded": False, "all_in": False},
                     {"team_id": "v", "stack": 1900, "bet": 100, "committed": 100, "folded": False, "all_in": False},
                     {"team_id": "w", "stack": 0, "bet": 100, "committed": 100, "folded": False, "all_in": True}],
            active_opponents=[1, 2])
        self.assertIsNone(player.top_three_action(sidepot, bot.Fold(), params))
        # Risk budget is rank-risk tolerance: aggressive calls below break-even
        # where chip_ev will not.
        face = self._tt_state("river", ["Ah", "Kh"], ["Qs", "Jc", "7d", "2h", "3s"],
                              1950, 0, 100, opp_allin=True, to_call=1900)
        face.can_raise, face.legal = False, ["fold", "call"]
        price = 1900 / (face.pot + 1900)
        original = bot.conditioned_equity
        bot.conditioned_equity = lambda state: price - 0.03
        try:
            self.assertIsNone(player.top_three_action(face, bot.Fold(), dict(params, risk_budget="chip_ev")))
            self.assertIsInstance(player.top_three_action(face, bot.Fold(), dict(params, risk_budget="aggressive")), bot.Call)
        finally:
            bot.conditioned_equity = original

    def test_stack_in_telemetry_is_decision_neutral(self):
        player = bot.MyBot()
        params = {"shove_policy": "top_three", "top_three_target": 1500, "risk_budget": "moderate",
                  "hands_remaining": "some", "bot_logging": "off", "reference_policy": True,
                  "calibrated_preflop": True, "street_range_weights": True}
        short = self._tt_state("preflop", ["As", "Ks"], [], 1950, 1900, 50)
        # A jam is counted but the chosen action is unchanged (still all-in).
        action = player.top_three_action(short, bot.Fold(), params)
        self.assertIsInstance(action, bot.Raise)
        self.assertEqual(player.stack_in["attempts"], 1)
        self.assertEqual(player.stack_in["candidates"], 1)
        self.assertGreater(player.stack_in["matched_chips"], 0)
        # Resolving the jam records the outcome, then clears the pending flag.
        player.pending_shove_read = ("v", 0, 0, 0, 1)
        player.jam_pending = True
        player.on_hand_end({"history": [
            {"seat": 0, "action": "all_in"}, {"seat": 1, "action": "call"}]})
        self.assertEqual(player.stack_in["called"], 1)
        self.assertFalse(player.jam_pending)
        # Baseline (preset off) records no stack-in activity at all.
        plain = bot.MyBot()
        plain.get_action(self._tt_state("preflop", ["As", "Ks"], [], 1950, 1900, 50))
        self.assertEqual(sum(plain.stack_in.values()), 0)

    def _deep_open(self, hole, params, stack=168000, open_to=220):
        return types.SimpleNamespace(
            street="preflop", me=0, button=1, big_blind=100, variant="nlhe", rules={},
            hole=list(hole), board=[], my_stack=stack, can_raise=True, can_check=False,
            to_call=open_to, current_bet=open_to, pot=open_to + 100, min_raise_to=2 * open_to,
            max_raise_to=stack, legal=["fold", "call", "raise"], parameters=params,
            history=[{"street": "preflop", "seat": 1, "action": "raise", "amount": open_to}],
            players=[{"team_id": "hero", "stack": stack, "bet": 0, "committed": 0, "folded": False, "all_in": False},
                     {"team_id": "v", "stack": 100000, "bet": open_to, "committed": open_to, "folded": False, "all_in": False}],
            active_opponents=[1])

    def _jam_call(self, hole, params, hero_stack=84119, hero_committed=1000, opp_committed=130064):
        return types.SimpleNamespace(
            street="river", me=0, button=1, big_blind=100, variant="nlhe", rules={},
            hole=list(hole), board=["Qs", "Jc", "7d", "2h", "3s"], my_stack=hero_stack,
            can_raise=False, can_check=False, to_call=min(hero_stack, opp_committed - hero_committed),
            current_bet=opp_committed, pot=hero_committed + opp_committed, min_raise_to=0,
            max_raise_to=hero_stack, legal=["fold", "call"], parameters=params,
            history=[{"street": "river", "seat": 1, "action": "all_in", "amount": opp_committed}],
            players=[{"team_id": "hero", "stack": hero_stack, "bet": hero_committed, "committed": hero_committed, "folded": False, "all_in": False},
                     {"team_id": "v", "stack": 0, "bet": opp_committed, "committed": opp_committed, "folded": False, "all_in": True}],
            active_opponents=[1])

    def test_contestable_call_keeps_dead_money_and_checks_matched_shoves(self):
        player = bot.MyBot()
        state = self._jam_call(["9s", "2h"], {})
        state.players.append({"team_id": "folded", "committed": 150, "folded": True})
        state.pot += 150
        price, refund, pot = player._contestable_call(state)
        self.assertEqual((refund, pot), (44945, 170388))
        self.assertAlmostEqual(price, 84119 / 170388)

        state.players[1]["committed"] = 85119
        state.pot -= 44945
        self.assertEqual(player._contestable_call(state)[1], 0)
        with patch.object(bot, "conditioned_equity", return_value=0.35) as estimate:
            result = player.matched_risk_guard(state, bot.Call(), {})
        self.assertIsInstance(result, bot.Fold)
        estimate.assert_called_once_with(state, stack_in="call")

    def test_guard_downgrade_stays_inside_cap_and_clears_rejected_read(self):
        player = bot.MyBot()
        state = self._deep_open(["Ad", "9c"], {}, open_to=1800)
        player.pending_shove_read = ("v", 1, 1, 0, 1)
        with patch.object(bot, "conditioned_equity", return_value=0.45):
            result = player.matched_risk_guard(state, bot.AllIn(), {"speculative_risk_bb": 50})
            self.assertIsInstance(result, bot.Raise)
            self.assertLessEqual(result.amount, 5000)
            self.assertIsNone(player.pending_shove_read)
            state.min_raise_to = 5200
            self.assertIsInstance(player.matched_risk_guard(state, bot.AllIn(), {"speculative_risk_bb": 50}),
                                  bot.Fold)

    def test_matched_risk_guard_caps_deep_shoves_and_reprices_calls(self):
        raw = {"strategy": "threshold", "shove_equity": 0.20, "bot_logging": "off", "shove_policy": "off"}
        # Raw 20% policy shoves any hand over 20% equity vs random at any depth.
        self.assertIsInstance(bot.MyBot().get_action(self._deep_open(["9d", "4c"], dict(raw, matched_risk_guard=False))), bot.AllIn)
        # The guard turns a deep weak shove into a capped value raise, never a shove.
        guarded = bot.MyBot().get_action(self._deep_open(["9d", "4c"], dict(raw, matched_risk_guard=True)))
        self.assertNotIsInstance(guarded, bot.AllIn)
        # Premium value shoves are preserved.
        self.assertIsInstance(bot.MyBot().get_action(self._deep_open(["Ks", "Kh"], dict(raw, matched_risk_guard=True))), bot.AllIn)
        # A call facing an overbet all-in is repriced on the contestable pot: a
        # dominated hand that the raw policy calls becomes a fold.
        self.assertIsInstance(bot.MyBot().get_action(self._jam_call(["9s", "2h"], dict(raw, matched_risk_guard=False))), bot.Call)
        self.assertIsInstance(bot.MyBot().get_action(self._jam_call(["9s", "2h"], dict(raw, matched_risk_guard=True))), bot.Fold)
        # Guard off reproduces the raw policy exactly.
        self.assertIsInstance(bot.MyBot().get_action(self._jam_call(["9s", "2h"], dict(raw, matched_risk_guard=False))), bot.Call)

    def _turn_overbet(self, hole):
        # Day 2 hand 16525 pattern: hero to act after a check on the turn with a
        # huge (about 39x pot) legal stack-in available.
        return types.SimpleNamespace(
            street="turn", me=0, button=1, big_blind=100, variant="nlhe", rules={},
            hole=list(hole), board=["Jh", "8d", "2c", "As"], my_stack=38776,
            can_raise=True, can_check=True, to_call=0, current_bet=0, pot=1000,
            min_raise_to=1000, max_raise_to=39776, legal=["check", "call", "raise"],
            history=[{"street": "turn", "seat": 1, "action": "check"}],
            players=[{"team_id": "hero", "stack": 38776, "bet": 0, "committed": 1250, "folded": False, "all_in": False},
                     {"team_id": "v", "stack": 38776, "bet": 0, "committed": 1250, "folded": False, "all_in": False}],
            active_opponents=[1],
            parameters={"bot_logging": "off", "matched_risk_guard": True, "shove_policy": "off",
                        "speculative_risk_bb": 100, "speculative_stack_fraction": 1.0},
        )

    def test_deep_overbet_priced_against_the_calling_range(self):
        # research-proposal-8: a deep overbet is priced against the strong range
        # that would call it, not the wide field. A mere second pair (equity high
        # vs the field, low vs callers) is downgraded; two pair or better is kept.
        player = bot.MyBot()
        second_pair = self._turn_overbet(["Qh", "Js"])
        # Raw field equity would clear the old bar; the calling-range equity does not.
        self.assertGreater(player.strength(second_pair, conditioned=True, stack_in="raise"), 0.50)
        self.assertLess(player.strength(second_pair, conditioned=True, stack_in="raise",
                                        call_ratio=second_pair.max_raise_to / second_pair.pot), 0.50)
        self.assertNotIsInstance(player.matched_risk_guard(second_pair, bot.AllIn(), second_pair.parameters),
                                 bot.AllIn)
        # A set of jacks beats the calling range and is preserved as a stack-in.
        set_jacks = self._turn_overbet(["Jd", "Jc"])
        self.assertIsInstance(player.matched_risk_guard(set_jacks, bot.AllIn(), set_jacks.parameters), bot.AllIn)

    def _prize_river(self, hole, board):
        return types.SimpleNamespace(
            street="river", me=0, button=1, big_blind=100, variant="nlhe", rules={},
            hole=list(hole), board=list(board), my_stack=9000,
            can_raise=True, can_check=True, to_call=0, current_bet=0, pot=2000,
            min_raise_to=1000, max_raise_to=11000, legal=["check", "call", "raise"],
            history=[{"street": "river", "seat": 1, "action": "check"}],
            players=[{"team_id": "hero", "stack": 9000, "bet": 1000, "committed": 1000, "folded": False, "all_in": False},
                     {"team_id": "v", "stack": 9000, "bet": 1000, "committed": 1000, "folded": False, "all_in": False}],
            active_opponents=[1],
            parameters={"bot_logging": "off", "shove_policy": "prize_chase", "top_six_target": 4000,
                        "prize_risk": "uncapped", "hands_remaining": "few"},
        )

    def test_prize_model_does_not_invent_a_chop_win(self):
        # research-proposal-8 royal-flush fixture: hero plays the board, so a call
        # always chops for zero net. The model must not credit a called full-pot
        # win that crosses the target. A genuine set (real outright win) still jams.
        player = bot.MyBot()
        player.round_buyin = 10000
        player.rebuys_available = 0
        royal = self._prize_river(["2h", "3d"], ["As", "Ks", "Qs", "Js", "Ts"])
        self.assertIsNone(player.prize_chase_action(royal, bot.Check(), royal.parameters))
        set_kings = self._prize_river(["Kh", "Kd"], ["9h", "8d", "2c", "5s", "Kc"])
        self.assertIsInstance(player.prize_chase_action(set_kings, bot.Check(), set_kings.parameters), bot.Raise)


class VariantTests(unittest.TestCase):
    def state(self, variant, street, hole, board):
        from pokerbots import GameState

        return GameState(dict(
            variant=variant, street=street, hole=hole, board=board, history=[], me=0,
            players=[dict(seat=0, folded=False), dict(seat=1, folded=False)],
        ))

    def test_omaha_cannot_play_a_royal_flush_on_the_board(self):
        hole = ["2h", "3d", "5c", "7s"]
        state = self.state("plo", "river", hole, ["As", "Ks", "Qs", "Js", "Ts"])
        self.assertLess(bot.variant_equity(state, [hole])[0], 0.1)

    def test_red_first_river_projects_one_more_card(self):
        hole = ["As", "Ks"]
        red = self.state("red_river", "river", hole, ["Qs", "Js", "2d", "3h", "Th"])
        black = self.state("red_river", "river", hole, ["Qs", "Js", "2d", "3h", "Tc"])
        last = self.state("red_river", "river2", hole, red.board + ["Ts"])
        self.assertFalse(bot.final_street(red))
        self.assertTrue(bot.final_street(black))
        self.assertTrue(bot.final_street(last))
        self.assertLess(bot.variant_equity(red, [hole])[0], 1)
        self.assertEqual(bot.variant_equity(last, [hole])[0], 1)

    def test_short_deck_ranks_flush_over_full_house_and_recognizes_wheel(self):
        board = ["Ac", "Ad", "6c", "7c", "8c"]
        flush, _ = bot.river_ranks(["Kc", "Qc"], board, "short_deck")
        full_house, _ = bot.river_ranks(["Ah", "6h"], board, "short_deck")
        wheel, _ = bot.river_ranks(["As", "9d"], ["6c", "7d", "8h", "Ks", "Qh"], "short_deck")
        self.assertGreater(flush, full_house)
        self.assertEqual(wheel >> 16, 0x49)

    def test_pineapple_can_discard_a_pair_to_keep_a_strong_draw(self):
        state = self.state("crazy_pineapple", "flop", ["Ah", "Kh", "2c"], ["Qh", "Jh", "2d"])
        player = bot.MyBot()
        self.assertEqual(player.get_discard(state).card, "2c")
        self.assertEqual(player.discarded, ("2c",))
        player.on_hand_start(state)
        self.assertEqual(player.discarded, ())

    def _pineapple_state(self, variant="crazy_pineapple"):
        return types.SimpleNamespace(
            variant=variant, street="flop", me=0, button=1, big_blind=100, rules={},
            hole=["Ah", "Kh", "Qh"], board=["Jh", "Tc", "2d"], my_stack=200,
            can_check=True, can_raise=True, to_call=0, current_bet=0, pot=150,
            min_raise_to=200, max_raise_to=5200, legal=["check", "call", "raise"],
            hand_number=1, history=[],
            players=[{"team_id": "hero", "stack": 200, "bet": 0, "committed": 50, "folded": False, "all_in": False},
                     {"team_id": "v", "stack": 5000, "bet": 100, "committed": 100, "folded": False, "all_in": False}],
            active_opponents=[types.SimpleNamespace(seat=1)],
            parameters={"bot_logging": "off", "shove_policy": "prize_chase"},
        )

    def test_pineapple_bets_with_prize_overlay_off(self):
        # research-proposal-8: Crazy Pineapple runs ordinary value betting with
        # the prize/setup overlay disabled. The temporary check/fold emergency
        # brake is removed; the matched-risk guard still applies.
        player = bot.MyBot()
        bet = bot.Raise(300)
        with (patch.object(player, "baseline", return_value=bet),
              patch.object(player, "prize_chase_action") as prize,
              patch.object(player, "deep_pressure") as setup):
            action = player.get_action(self._pineapple_state())
            self.assertIs(action, bet)     # ordinary value bet kept, not check/fold
            prize.assert_not_called()      # prize overlay disabled in Pineapple
            setup.assert_not_called()      # setup overlay disabled in Pineapple
        # Control: the same overlay is active outside Pineapple.
        with (patch.object(player, "baseline", return_value=bet),
              patch.object(player, "prize_chase_action", return_value=None) as prize,
              patch.object(player, "deep_pressure", return_value=None) as setup):
            player.get_action(self._pineapple_state("nlhe"))
            prize.assert_called_once()     # overlay consulted for NLHE
            setup.assert_called_once()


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


def boundary_controls():
    """Compare immediate threshold neighbors against an equal-risk placebo."""
    for threshold in (50, 63, 75, 87, 100):
        for jump in (0, 0.25):
            differences = []
            for seed in range(120):
                rng = random.Random(177000 + seed)
                arms = ((threshold, threshold + 1), (threshold - 8, threshold + 1))
                counts = [{}, {}]
                scores = [0, 0]
                for _ in range(160):
                    draw, value = rng.random(), rng.random() < 0.5
                    for i, grid in enumerate(arms):
                        size = bot.choose_size(100, grid, 1 if value else -1, counts[i])
                        if not size:
                            continue
                        folded = draw < 0.27 + 0.002 * (size - 50) + jump * (size > threshold)
                        folds, n, _ = counts[i].get(size, (0, 0, 0))
                        counts[i][size] = (folds + folded, n + 1, 0)
                        scores[i] += (0 if folded else size) if value else (100 if folded else -size)
                differences.append((scores[0] - scores[1]) / 160)
            print("threshold", threshold, "jump", jump, "adjacent minus equal-risk placebo",
                  interval(differences))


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


class CallingStation(PassiveOpponent):
    def baseline(self, state):
        return bot.Check() if state.can_check else bot.Call()


def play(players, modes, deals, hero_seat):
    seats = len(players)
    stacks = [10000] * seats
    rebuys = [0] * seats
    totals = Counter()
    for hand, cards in enumerate(deals):
        for seat, stack in enumerate(stacks):
            if stack == 0 and rebuys[seat] < 50:
                stacks[seat] = 10000
                rebuys[seat] += 1
        if min(stacks) == 0:
            break
        button = hand % seats
        small_blind = button if seats == 2 else (button + 1) % seats
        big_blind = (small_blind + 1) % seats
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

        commit(small_blind, min(50, stacks[small_blind]))
        commit(big_blind, min(100, stacks[big_blind]))
        for street, visible in zip(("preflop", "flop", "turn", "river"), (0, 3, 4, 5)):
            if street != "preflop":
                for player in players_state:
                    player.bet = 0
            seat = ((big_blind if street == "preflop" else button) + 1) % seats
            last_raise = 100
            remaining = {i for i, p in enumerate(players_state) if not p.folded and not p.all_in}
            while remaining:
                player = players_state[seat]
                opponents = [p for i, p in enumerate(players_state) if i != seat and not p.folded]
                if not opponents:
                    break
                current = max(p.bet for p in players_state)
                due = max(0, current - player.bet)
                if seat not in remaining or (all(p.all_in for p in opponents) and not due):
                    remaining.discard(seat)
                    seat = (seat + 1) % seats
                    continue
                maximum = min(player.bet + player.stack, max(p.bet + p.stack for p in opponents))
                minimum = current + last_raise
                can_raise = maximum >= minimum and any(not p.all_in for p in opponents)
                legal = ["check"] if due == 0 else ["call", "fold"]
                if can_raise:
                    legal.append("raise")
                state = types.SimpleNamespace(
                    hole=cards[seat*2:seat*2+2], board=cards[2*seats:2*seats+visible], street=street,
                    variant="holdem", rules={}, me=seat, button=button, players=players_state,
                    pot=sum(p.committed for p in players_state), current_bet=current,
                    to_call=due, min_raise_to=minimum, max_raise_to=maximum, legal=legal,
                    can_check=due == 0, can_raise=can_raise, history=history,
                    my_stack=player.stack, active_opponents=opponents, big_blind=100,
                    parameters={"bot_logging": "off", "shove_policy": "off",
                                "river_policy": "off" if modes[seat].startswith("reference") else modes[seat],
                                "reference_policy": modes[seat].startswith("reference"),
                                "geometric_value": modes[seat] == "reference_geometric",
                                "selective_steal": modes[seat] == "reference_steal",
                                "calibrated_preflop": modes[seat] not in ("reference_old", "reference_post"),
                                "street_range_weights": modes[seat] not in ("reference_old", "reference_pre"),
                                "scale_river_sizes": True})
                start = perf_counter()
                action = players[seat].get_action(state)
                elapsed = perf_counter() - start
                name = type(action).__name__.lower()
                assert name in legal and (name != "raise" or minimum <= action.amount <= maximum)
                if seat == hero_seat:
                    totals["decisions"] += 1
                    if name == "raise" and players[seat].geometric_turn:
                        if street in ("turn", "river"):
                            totals[f"geometric_{street}_bets"] += 1
                    if (name == "raise" and players[seat].pending_steal
                            and players[seat].pending_steal[1] == len(history)):
                        totals["steal_trials" if players[seat].pending_steal[3] else "steal_observations"] += 1
                    totals["max_ms"] = max(totals["max_ms"], elapsed * 1000)
                    if players[seat].pending and name == "raise":
                        totals["overlay_bets"] += 1
                        opponent_seat = players[seat].pending[4]
                        overlay = (state.pot, player.committed, opponent_seat)
                        totals[f"size_{action.amount/state.pot:.2f}"] += 1
                elif street == "river" and players[hero_seat].pending:
                    totals[f"response_{name}"] += 1
                history.append(dict(street=street, seat=seat, action=name,
                                    amount=action.amount - player.bet if name == "raise" else min(due, player.stack),
                                    pot_before=state.pot))
                remaining.remove(seat)
                if name == "fold":
                    player.folded = True
                if name == "call":
                    commit(seat, min(due, player.stack))
                if name == "raise":
                    commit(seat, action.amount - player.bet)
                    last_raise = action.amount - current
                    remaining = {i for i, p in enumerate(players_state)
                                 if i != seat and not p.folded and not p.all_in}
                seat = (seat + 1) % seats
            if sum(not p.folded for p in players_state) == 1:
                break
        ranks = [bot.rank_hand((*cards[i*2:i*2+2], *cards[2*seats:])) for i in range(seats)]
        payout = [0] * seats
        previous = 0
        for level in sorted({p.committed for p in players_state} - {0}):
            contributors = [i for i, p in enumerate(players_state) if p.committed >= level]
            eligible = [i for i in contributors if not players_state[i].folded]
            if not eligible:
                assert len(contributors) == 1
                eligible = contributors
            best = max(ranks[i] for i in eligible)
            winners = [i for i in eligible if ranks[i] == best]
            winners.sort(key=lambda i: (i - button - 1) % seats)
            share, odd = divmod((level - previous) * len(contributors), len(winners))
            for index, winner in enumerate(winners):
                payout[winner] += share + (index < odd)
            previous = level
        stacks = [p.stack + chips for p, chips in zip(players_state, payout)]
        assert sum(stacks) == 10000 * (seats + sum(rebuys))
        if overlay is not None:
            pot, committed, villain = overlay
            showdown = (1 + (ranks[hero_seat] > ranks[villain]) -
                        (ranks[hero_seat] < ranks[villain])) / 2
            totals["incremental_chips"] += (
                payout[hero_seat] - (players_state[hero_seat].committed - committed) - showdown * pot
            )
        for player in players:
            player.on_hand_end({"history": history})
    return [stack - 10000 * (1 + rebuy) for stack, rebuy in zip(stacks, rebuys)], totals


def blind_sweep(target, calibrated):
    from itertools import combinations
    bb = bot.MyBot()
    state = types.SimpleNamespace(
        parameters={"reference_policy": True, "calibrated_preflop": calibrated, "bot_logging": "off",
                    "shove_policy": "off"},
        street="preflop", me=1, button=0, big_blind=100, my_stack=9900,
        players=[{"team_id": "sb", "bet": target, "stack": 10000-target},
                 {"team_id": "bb", "bet": 100, "stack": 9900}],
        active_opponents=[0], history=[{"street": "preflop", "action": "raise", "seat": 0}],
        pot=100+target, to_call=target-100, current_bet=target, can_raise=2*target-100 <= 10000,
        min_raise_to=2*target-100, max_raise_to=10000, can_check=False,
        legal=["fold", "call", "raise"],
    )
    counts = Counter()
    for hole in combinations(bot.DECK, 2):
        state.hole = hole
        counts[type(bb.get_action(state)).__name__.lower()] += 1
    return counts


def matches(opponents=(bot.MyBot, ThresholdOpponent, PassiveOpponent), seats=2, seeds=12, hands=50,
            modes=("off", "range_standard", "range", "range_value"), seed_start=88000):
    for opponent in opponents:
        results = {mode: [] for mode in modes}
        logs = {mode: Counter() for mode in modes}
        for seed in range(seeds):
            rng = random.Random(seed_start + seed)
            deals = [rng.sample(bot.DECK, seats * 2 + 5) for _ in range(hands)]
            for mode in modes:
                pair = []
                for seat in (seed % seats, (seed + seats // 2) % seats):
                    players = [factory() for factory in
                               (opponent if isinstance(opponent, tuple) else (opponent,) * seats)]
                    settings = ["off"] * seats
                    players[seat], settings[seat] = bot.MyBot(), mode
                    pnl, counts = play(players, settings, deals, seat)
                    pair.append((pnl[seat], all(pnl[seat] > score for i, score in enumerate(pnl) if i != seat)))
                    for key, count in counts.items():
                        if key == "max_ms":
                            logs[mode][key] = max(logs[mode][key], count)
                        else:
                            logs[mode][key] += count
                results[mode].append(pair)
        print(seats, "seats", opponent if isinstance(opponent, tuple) else opponent.__name__)
        for mode, pairs in results.items():
            net = [sum(item[0] for item in pair) / 2 for pair in pairs]
            baseline = [sum(item[0] for item in pair) / 2 for pair in results["off"]]
            reference = [sum(item[0] for item in pair) / 2
                         for pair in results.get("reference", results["off"])]
            print(mode, "P&L/match", interval(net), "delta", interval(a-b for a,b in zip(net, baseline)),
                  "vs reference", interval(a-b for a,b in zip(net, reference)),
                  "firsts", sum(item[1] for pair in pairs for item in pair), f"/{2 * seeds}", dict(logs[mode]))


if __name__ == "__main__":
    if "--test" in sys.argv:
        unittest.main(argv=[sys.argv[0]])
    elif "--blind-defense" in sys.argv:
        for target in (200, 300, 600, 2000):
            print(target, {name: dict(blind_sweep(target, enabled))
                           for name, enabled in (("old", False), ("calibrated", True))})
        lineup = (bot.MyBot, ThresholdOpponent, PassiveOpponent, CallingStation,
                  bot.MyBot, ThresholdOpponent)
        for seed in (347000, 357000):
            matches((lineup,), seats=6, seeds=12, seed_start=seed,
                    modes=("off", "reference_old", "reference_pre", "reference_post", "reference"))
    elif "--two-street" in sys.argv:
        matches((PassiveOpponent, ThresholdOpponent), seats=2, seeds=8, seed_start=367000,
                modes=("off", "reference", "reference_geometric", "reference_steal"))
    elif "--boundaries" in sys.argv:
        boundary_controls()
    elif "--reference" in sys.argv:
        for seed in (156000, 166000):
            matches(((bot.MyBot, ThresholdOpponent, PassiveOpponent, CallingStation,
                      bot.MyBot, ThresholdOpponent),), seats=6, seeds=12,
                    modes=("off", "reference"), seed_start=seed)
    elif "--holdout" in sys.argv:
        matches(((bot.MyBot, ThresholdOpponent, PassiveOpponent) * 2,),
                seats=6, seed_start=99000)
        matches((CallingStation,), seed_start=99001)
    else:
        synthetic()
        matches((bot.MyBot, ThresholdOpponent, PassiveOpponent, CallingStation))
        matches(((bot.MyBot, ThresholdOpponent, PassiveOpponent) * 2,), seats=6)

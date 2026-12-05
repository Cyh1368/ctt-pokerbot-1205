from pokerbots import AllIn, Bot, Call, Check, Fold
from pokerbots.helpers import equity


LIVE_PARAMETERS = {
    "shove_equity": {
        "type": "number",
        "label": "Minimum equity to go all-in",
        "min": 0.0,
        "max": 1.0,
        "default": 0.20,
    },
}


class MyBot(Bot):
    def get_action(self, state):
        settings = getattr(state, "parameters", None) or {}
        threshold = settings.get("shove_equity", LIVE_PARAMETERS["shove_equity"]["default"])
        opponents = len(state.active_opponents)
        if opponents:
            strength = equity(state.hole, state.board, opponents, state.variant, iterations=500)
            if strength >= threshold:
                if state.can_raise:
                    return AllIn()
                if "call" in state.legal:
                    return Call()
        return Check() if state.can_check else Fold()

"""Resolve button gestures and track effects that follow a physical press."""

from dataclasses import dataclass


MOMENTARY = "momentary"
MOMENTARY_EFFECTS = frozenset({"spotlight", "magnifier", "laser"})
GESTURES = {
    "single": "Pulsación simple",
    "double": "Doble pulsación",
    "hold": "Pulsación prolongada",
    MOMENTARY: "Mientras mantienes pulsado",
}


@dataclass(slots=True)
class PendingPress:
    event: object
    actions: dict
    deadline: float
    released: bool = False
    consumed: bool = False


class GestureRouter:
    DOUBLE_WINDOW = 0.32
    HOLD_TIME = 0.60

    def __init__(self, dispatch, show_momentary):
        self.dispatch = dispatch
        self.show_momentary = show_momentary
        self.pending = {}
        self.held_effects = {}

    def clear(self):
        self.pending.clear()
        if self.held_effects:
            self.held_effects.clear()
            self.show_momentary(None)

    def advance(self, now):
        for signature, item in tuple(self.pending.items()):
            if self.pending.get(signature) is not item or now < item.deadline:
                continue
            if item.released:
                self.pending.pop(signature)
                self.emit(item, "single")
            elif not item.consumed and "hold" in item.actions:
                item.consumed = True
                self.emit(item, "hold")

    def emit(self, item, gesture):
        action = item.actions.get(gesture)
        if action is not None:
            self.dispatch(action, item.event)

    def feed(self, event, actions):
        if event.state not in {"press", "release"}:
            return
        self.advance(event.received)
        signature = event.signature
        if event.state == "release" and signature in self.held_effects:
            self.held_effects.pop(signature)
            latest = next(reversed(self.held_effects), None)
            self.show_momentary(self.held_effects.get(latest))
            return
        if MOMENTARY in actions:
            if event.state == "press" and signature not in self.held_effects:
                mode = actions[MOMENTARY]
                self.held_effects[signature] = mode
                self.show_momentary(mode)
            return
        item = self.pending.get(signature)
        if event.state == "release":
            if item is None:
                return
            if not item.consumed and "double" in item.actions:
                item.released = True
                item.deadline = event.received + self.DOUBLE_WINDOW
            else:
                self.pending.pop(signature)
                if not item.consumed:
                    self.emit(item, "single")
            return
        if not actions:
            return
        if item is not None and item.released:
            item.released = False
            item.consumed = True
            self.emit(item, "double")
        elif item is None:
            if actions.keys() == {"single"}:
                self.dispatch(actions["single"], event)
            else:
                self.pending[signature] = PendingPress(event, actions, event.received + self.HOLD_TIME)

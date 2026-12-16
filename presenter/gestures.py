"""Resolve a single action per press, double press, or hold."""

from dataclasses import dataclass


GESTURES = {"single": "Pulsación simple", "double": "Doble pulsación", "hold": "Pulsación prolongada"}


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

    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.pending = {}

    def clear(self):
        self.pending.clear()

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

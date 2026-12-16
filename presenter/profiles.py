import json
import os
from pathlib import Path
import tempfile
from dataclasses import asdict, dataclass, field

from .identification import RemoteIdentity
from .effect_settings import EffectSettings, MODES
from .gestures import GESTURES, MOMENTARY, MOMENTARY_EFFECTS


ACTIONS = {
    "previous": "Diapositiva anterior",
    "next": "Diapositiva siguiente",
    "size_up": "Aumentar tamaño",
    "size_down": "Reducir tamaño",
    "primary": "Acción principal / dibujar",
    "cycle": "Cambiar modo",
    "clear": "Borrar anotaciones",
    "normal": "Modo normal",
    "spotlight": "Modo Spotlight",
    "magnifier": "Modo lupa",
    "laser": "Modo láser",
    "drawing": "Modo dibujo",
    "freeze": "Congelar / reanudar pantalla",
    "timer": "Iniciar / pausar temporizador",
    "timer_reset": "Reiniciar temporizador",
    "undo": "Deshacer anotación",
    "redo": "Rehacer anotación",
}
BASE_PROFILES = ("PowerPoint", "Docencia y programación", "Navegación web",
                 "Presentación general", "Personalizado")


@dataclass
class Preferences:
    actions_enabled: bool = False
    direct_hid: bool = False
    preview_mode: str = "spotlight"

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict):
            return cls()
        preview = data.get("preview_mode")
        return cls(actions_enabled=data.get("actions_enabled") is True,
                   direct_hid=data.get("direct_hid") is True,
                   preview_mode=preview if isinstance(preview, str) and preview in MODES else "spotlight")


@dataclass
class Profile:
    name: str
    bindings: dict[tuple[str, str, str], str] = field(default_factory=dict)
    extra_bindings: dict[tuple[str, str, str, str], str] = field(default_factory=dict)
    navigation: str = "slides"

    def bind(self, action, signature, gesture="single"):
        if action not in ACTIONS:
            raise ValueError("Función desconocida.")
        if gesture not in GESTURES:
            raise ValueError("Gesto desconocido.")
        device, kind, code = signature
        if not device or kind not in {"key", "mouse", "hid"} or not code:
            raise ValueError("Evento incompatible con el aprendizaje.")
        if gesture == MOMENTARY and action not in MOMENTARY_EFFECTS:
            raise ValueError("Este gesto está disponible para Spotlight, lupa y puntero láser.")
        self.extra_bindings.pop((*signature, MOMENTARY), None)
        if gesture == MOMENTARY:
            self.bindings.pop(signature, None)
            self.extra_bindings = {key: value for key, value in self.extra_bindings.items() if key[:3] != signature}
        # A function can have one button per interface and can coexist across transports.
        if gesture == "single":
            self.bindings = {key: value for key, value in self.bindings.items()
                             if key[0] != device or value != action}
            self.bindings[signature] = action
        else:
            self.extra_bindings = {key: value for key, value in self.extra_bindings.items()
                                   if key[0] != device or key[3] != gesture or value != action}
            self.extra_bindings[(*signature, gesture)] = action

    def actions_for(self, signature):
        actions = {}
        if signature in self.bindings:
            actions["single"] = self.bindings[signature]
        for gesture in ("double", "hold", MOMENTARY):
            value = self.extra_bindings.get((*signature, gesture))
            if value is not None:
                actions[gesture] = value
        return actions

    def entries(self):
        for key, action in sorted(self.bindings.items()):
            yield key, "single", action
        for key, action in sorted(self.extra_bindings.items()):
            yield key[:3], key[3], action

    def as_json(self):
        return {
            "name": self.name,
            "navigation": self.navigation,
            "bindings": [
                {"device": device, "kind": kind, "code": code, "action": action, "gesture": gesture}
                for (device, kind, code), gesture, action in self.entries()
            ],
        }

    @classmethod
    def from_json(cls, data):
        name = data["name"]
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            raise ValueError("Nombre de perfil inválido.")
        default_navigation = "browser" if name == "Navegación web" else "slides"
        navigation = data.get("navigation", default_navigation)
        if navigation not in {"slides", "browser"}:
            raise ValueError("Navegación de perfil inválida.")
        profile = cls(name, navigation=navigation)
        for binding in data["bindings"]:
            signature = tuple(binding[key] for key in ("device", "kind", "code"))
            if not all(isinstance(value, str) for value in signature):
                raise ValueError("Firma de botón inválida.")
            profile.bind(binding["action"], signature, binding.get("gesture", "single"))
        return profile


class ProfileStore:
    def __init__(self, path):
        self.path = Path(path)
        self.profiles = {name: self.template(name) for name in BASE_PROFILES}
        self.active = "Presentación general"
        self.remotes = {}
        self.effects = EffectSettings()
        self.preferences = Preferences()
        self.error = ""
        try:
            self.load()
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.error = f"No se pudo leer la configuración. Se conserva el archivo original. {exc}"

    @property
    def current(self):
        return self.profiles[self.active]

    @staticmethod
    def template(name):
        return Profile(name, navigation="browser" if name == "Navegación web" else "slides")

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        if data["version"] != 1:
            raise ValueError("Versión de configuración no compatible.")
        profiles = {}
        for profile_data in data["profiles"]:
            profile = Profile.from_json(profile_data)
            if profile.name in profiles:
                raise ValueError("Nombre de perfil duplicado.")
            profiles[profile.name] = profile
        if not data.get("custom_profiles", False):
            for name in BASE_PROFILES:
                profiles.setdefault(name, self.template(name))
        if data["active"] not in profiles:
            raise ValueError("Perfil activo inválido.")
        remotes = {}
        for remote_data in data.get("remotes", []):
            remote = RemoteIdentity.from_json(remote_data)
            remotes[remote.transport, remote.group] = remote
        effects = EffectSettings.from_json(data.get("effects", {}))
        self.profiles, self.active = profiles, data["active"]
        self.remotes = remotes
        self.effects = effects
        self.preferences = Preferences.from_json(data.get("preferences"))

    def save(self):
        if self.error:
            raise OSError(self.error)
        data = {"version": 1, "active": self.active, "custom_profiles": True,
                "profiles": [profile.as_json() for profile in self.profiles.values()],
                "remotes": [remote.as_json() for remote in self.remotes.values()],
                "effects": self.effects.as_json(),
                "preferences": asdict(self.preferences)}
        write_json(self.path, data)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", delete=False,
            dir=path.parent, suffix=".tmp"
        ) as file:
            temporary = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

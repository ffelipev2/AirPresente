import json
import os
from pathlib import Path
import tempfile
from dataclasses import dataclass, field

from .identification import RemoteIdentity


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
    "undo": "Deshacer anotación",
    "redo": "Rehacer anotación",
}
BASE_PROFILES = ("PowerPoint", "Docencia y programación", "Navegación web",
                 "Presentación general", "Personalizado")


@dataclass
class Profile:
    name: str
    bindings: dict[tuple[str, str, str], str] = field(default_factory=dict)

    def bind(self, action, signature):
        if action not in ACTIONS:
            raise ValueError("Función desconocida.")
        device, kind, code = signature
        if not device or kind not in {"key", "mouse", "hid"} or not code:
            raise ValueError("Evento incompatible con el aprendizaje.")
        # A function can have one button per interface and can coexist across transports.
        self.bindings = {
            key: value for key, value in self.bindings.items()
            if key[0] != device or value != action
        }
        self.bindings[signature] = action

    def as_json(self):
        return {
            "name": self.name,
            "bindings": [
                {"device": device, "kind": kind, "code": code, "action": action}
                for (device, kind, code), action in sorted(self.bindings.items())
            ],
        }

    @classmethod
    def from_json(cls, data):
        name = data["name"]
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            raise ValueError("Nombre de perfil inválido.")
        profile = cls(name)
        for binding in data["bindings"]:
            signature = tuple(binding[key] for key in ("device", "kind", "code"))
            if not all(isinstance(value, str) for value in signature):
                raise ValueError("Firma de botón inválida.")
            profile.bind(binding["action"], signature)
        return profile


class ProfileStore:
    def __init__(self, path):
        self.path = Path(path)
        self.profiles = {name: Profile(name) for name in BASE_PROFILES}
        self.active = "Presentación general"
        self.remotes = {}
        self.error = ""
        try:
            self.load()
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self.error = f"No se pudo leer la configuración. Se conserva el archivo original. {exc}"

    @property
    def current(self):
        return self.profiles[self.active]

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
        for name in BASE_PROFILES:
            profiles.setdefault(name, Profile(name))
        if data["active"] not in profiles:
            raise ValueError("Perfil activo inválido.")
        remotes = {}
        for remote_data in data.get("remotes", []):
            remote = RemoteIdentity.from_json(remote_data)
            remotes[remote.transport, remote.group] = remote
        self.profiles, self.active = profiles, data["active"]
        self.remotes = remotes

    def save(self):
        if self.error:
            raise OSError(self.error)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "active": self.active,
                "profiles": [profile.as_json() for profile in self.profiles.values()],
                "remotes": [remote.as_json() for remote in self.remotes.values()]}
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", delete=False,
                dir=self.path.parent, suffix=".tmp"
            ) as file:
                temporary = Path(file.name)
                json.dump(data, file, ensure_ascii=False, indent=2)
                file.write("\n")
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

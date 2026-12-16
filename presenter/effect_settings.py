"""Validated presentation settings shared by the controls and overlays."""

from dataclasses import asdict, dataclass, fields


MODES = {
    "normal": "Normal",
    "spotlight": "Spotlight",
    "magnifier": "Lupa",
    "laser": "Puntero láser",
    "drawing": "Dibujo",
}
SHAPES = {"free": "Trazo libre", "line": "Línea", "arrow": "Flecha",
          "circle": "Círculo", "rectangle": "Rectángulo"}
LIMITS = {
    "spot_size": (100, 920), "spot_opacity": (10, 95), "spot_softness": (0, 95),
    "lens_size": (100, 620), "lens_zoom": (125, 500), "laser_size": (6, 64),
    "laser_trail": (0, 1500), "ink_width": (1, 30), "ink_opacity": (10, 100),
    "minutes": (1, 180), "alert_seconds": (5, 300),
}


@dataclass
class EffectSettings:
    spot_size: int = 290
    spot_opacity: int = 62
    spot_softness: int = 28
    spot_shape: str = "circle"
    lens_size: int = 260
    lens_zoom: int = 220
    laser_color: str = "#ff5468"
    laser_size: int = 17
    laser_trail: int = 460
    laser_on_air_mouse: bool = False
    ink_color: str = "#65dcff"
    ink_width: int = 5
    ink_opacity: int = 92
    ink_shape: str = "free"
    minutes: int = 20
    alert_seconds: int = 60

    def as_json(self):
        return asdict(self)

    @classmethod
    def from_json(cls, data):
        result = cls()
        for field in fields(result):
            name = field.name
            if name not in data:
                continue
            value = data[name]
            if name in LIMITS:
                low, high = LIMITS[name]
                if type(value) is not int:
                    continue
                value = max(low, min(high, value))
            elif name == "laser_on_air_mouse":
                if type(value) is not bool:
                    continue
            elif name == "ink_shape":
                if not isinstance(value, str) or value not in SHAPES:
                    continue
            elif name == "spot_shape":
                if value not in ("circle", "rectangle"):
                    continue
            elif (not isinstance(value, str) or len(value) != 7 or value[0] != "#"
                  or any(char not in "0123456789abcdefABCDEF" for char in value[1:])):
                continue
            setattr(result, name, value)
        return result

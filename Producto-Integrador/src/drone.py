"""
drone.py - API del dominio de DroneScript.

Define qué palabras clave son COMANDOS (sentencias) y cuáles son SENSORES
(expresiones de solo lectura), con su firma de tipos. La usan las tres fases:
  - parser.py      -> decide si una palabra clave inicia un comando o es un sensor
  - semantic_*.py  -> valida dirección, número y tipo de argumentos
  - interpreter.py -> ejecuta los comandos sobre DroneSimulator
"""

import math
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class CommandSpec:
    params: tuple = ()            # tipos esperados: 'decimal', 'texto', 'cualquiera'
    min_args: int = 0
    needs_direction: bool = False
    description: str = ""


COMMANDS: Dict[str, CommandSpec] = {
    # --- control ---
    "despegar":         CommandSpec(("decimal",), 0, description="Despega (altura opcional, 10 m por defecto)"),
    "aterrizar":        CommandSpec(description="Aterriza en la posición actual"),
    "regresar_base":    CommandSpec(description="Vuelve a (0, 0) y aterriza"),
    "emergencia":       CommandSpec(description="Aterrizaje de emergencia inmediato"),
    "detener":          CommandSpec(description="Detiene el movimiento (velocidad 0)"),
    "iniciar_mision":   CommandSpec(("texto",), 0, description="Marca el inicio de una misión"),
    "finalizar_mision": CommandSpec(description="Marca el fin de la misión"),
    "pausar_mision":    CommandSpec(),
    "reanudar_mision":  CommandSpec(),
    # --- movimiento ---
    "mover":            CommandSpec(("decimal",), 1, True, "Mueve N metros en una dirección absoluta"),
    "avanzar":          CommandSpec(("decimal",), 1, description="Avanza N metros según el rumbo"),
    "retroceder":       CommandSpec(("decimal",), 1, description="Retrocede N metros según el rumbo"),
    "subir":            CommandSpec(("decimal",), 1, description="Sube N metros"),
    "bajar":            CommandSpec(("decimal",), 1, description="Baja N metros"),
    "rotar":            CommandSpec(("decimal",), 1, description="Gira N grados (horario)"),
    "acelerar":         CommandSpec(("decimal",), 1, description="Fija la velocidad en m/s"),
    "frenar":           CommandSpec(),
    "mantener_altura":  CommandSpec(),
    "orbitar":          CommandSpec(("decimal",), 1, description="Orbita con radio N"),
    # --- GPS / navegación ---
    "ir_a":             CommandSpec(("decimal", "decimal"), 2, description="Navega a la coordenada (x, y)"),
    "navegar":          CommandSpec(("decimal", "decimal"), 2, description="Igual que ir_a"),
    "waypoint":         CommandSpec(("decimal", "decimal"), 2, description="Guarda un punto de ruta"),
    # --- cámara / sensores / comunicación / IA ---
    "escanear":         CommandSpec(description="Escanea el entorno"),
    "activar_camara":   CommandSpec(),
    "desactivar_camara": CommandSpec(),
    "tomar_foto":       CommandSpec(("texto",), 0, description="Toma una foto (etiqueta opcional)"),
    "grabar_video":     CommandSpec(),
    "detener_video":    CommandSpec(),
    "zoom":             CommandSpec(("decimal",), 1),
    "cargar":           CommandSpec(description="Recarga la batería (solo en tierra)"),
    "transmitir":       CommandSpec(("cualquiera",), 1, description="Envía un dato a la estación"),
    "enviar_datos":     CommandSpec(("cualquiera",), 1),
    "activar_alarma":   CommandSpec(),
    "desactivar_alarma": CommandSpec(),
    "evitar_colision":  CommandSpec(),
    "modo_autonomo":    CommandSpec(),
    "patrullar":        CommandSpec(),
    "explorar":         CommandSpec(),
    "mapear":           CommandSpec(),
}

# Sensores: se leen dentro de expresiones y no se pueden asignar.
SENSORS: Dict[str, str] = {
    "nivel_bateria": "entero",
    "bateria": "entero",
    "energia": "entero",
    "sensor_distancia": "decimal",
    "detectar_obstaculo": "booleano",
    "latitud": "decimal",
    "longitud": "decimal",
    "temperatura": "decimal",
    "sensor_temperatura": "decimal",
    "temperatura_motor": "decimal",
    "viento": "decimal",
    "humedad": "decimal",
}

DIRECTIONS = {  # vector unitario (x = este, y = norte, z = arriba)
    "norte": (0, 1, 0), "sur": (0, -1, 0), "este": (1, 0, 0), "oeste": (-1, 0, 0),
    "noreste": (0.7071, 0.7071, 0), "noroeste": (-0.7071, 0.7071, 0),
    "sureste": (0.7071, -0.7071, 0), "suroeste": (-0.7071, -0.7071, 0),
    "arriba": (0, 0, 1), "abajo": (0, 0, -1),
    "izquierda": None, "derecha": None,   # relativas al rumbo
}

OBSTACLE_Y = 40.0          # pared simulada al norte, en y = 40 m
BATTERY_PER_METER = 0.25   # % de batería por metro recorrido


class DroneError(Exception):
    """Error del dominio en tiempo de ejecución (p. ej. mover sin despegar)."""


class DroneSimulator:
    """Estado simulado del dron. Determinista para que las pruebas sean repetibles."""

    def __init__(self, log, fmt=str):
        self.log = log                 # función que recibe cada línea de salida
        self.fmt = fmt                 # formato de valores (verdadero/falso, decimales)
        self.x = self.y = self.z = 0.0
        self.heading = 0.0             # grados, 0 = norte, sentido horario
        self.battery = 100.0
        self.flying = False
        self.speed = 0.0
        self.photos = 0
        self.waypoints: List[tuple] = []

    # ---------------- sensores ----------------
    def read(self, name: str):
        if name in ("nivel_bateria", "bateria", "energia"):
            return int(self.battery)
        if name == "sensor_distancia":
            return round(max(0.0, OBSTACLE_Y - self.y), 2)
        if name == "detectar_obstaculo":
            return self.y >= OBSTACLE_Y - 5
        if name == "latitud":
            return round(self.y, 2)
        if name == "longitud":
            return round(self.x, 2)
        if name in ("temperatura", "sensor_temperatura"):
            return 24.5
        if name == "temperatura_motor":
            return round(30.0 + (100 - self.battery) * 0.2, 2)
        if name == "viento":
            return 12.0
        if name == "humedad":
            return 55.0
        raise DroneError(f"Sensor desconocido '{name}'")

    # ---------------- utilidades ----------------
    def _need_flying(self, cmd: str):
        if not self.flying:
            raise DroneError(f"El dron debe despegar antes de '{cmd}'")

    def _spend(self, meters: float):
        self.battery -= abs(meters) * BATTERY_PER_METER
        if self.battery <= 0:
            self.battery = 0
            self.flying, self.z = False, 0.0
            raise DroneError("Batería agotada: aterrizaje forzoso")

    def _move(self, dx: float, dy: float, dz: float, dist: float):
        self._spend(dist)
        # redondeo para evitar residuos de punto flotante (p. ej. -0.0 tras girar)
        self.x = round(self.x + dx * dist, 6) + 0.0
        self.y = round(self.y + dy * dist, 6) + 0.0
        new_z = round(self.z + dz * dist, 6) + 0.0
        if new_z < 0:
            raise DroneError("La altura no puede ser negativa (use 'aterrizar')")
        self.z = new_z

    def status(self) -> str:
        return f"pos=({self.x:.1f}, {self.y:.1f}) alt={self.z:.1f}m rumbo={self.heading:.0f}° bat={int(self.battery)}%"

    # ---------------- comandos ----------------
    def execute(self, cmd: str, direction: Optional[str], args: list):
        if cmd == "despegar":
            if self.flying:
                raise DroneError("El dron ya está en vuelo")
            if self.battery < 5:
                raise DroneError("Batería insuficiente para despegar")
            self.flying, self.z = True, float(args[0]) if args else 10.0
            self._spend(self.z)
        elif cmd in ("aterrizar", "emergencia"):
            self._need_flying(cmd)
            self.flying, self.z, self.speed = False, 0.0, 0.0
        elif cmd == "regresar_base":
            self._need_flying(cmd)
            self._spend(math.hypot(self.x, self.y))
            self.x = self.y = self.z = 0.0
            self.flying = False
        elif cmd == "mover":
            self._need_flying(cmd)
            vec = DIRECTIONS[direction]
            if vec is None:   # izquierda / derecha: perpendicular al rumbo
                ang = math.radians(self.heading + (-90 if direction == "izquierda" else 90))
                vec = (math.sin(ang), math.cos(ang), 0)
            self._move(*vec, float(args[0]))
        elif cmd in ("avanzar", "retroceder"):
            self._need_flying(cmd)
            sign = 1 if cmd == "avanzar" else -1
            ang = math.radians(self.heading)
            self._move(sign * math.sin(ang), sign * math.cos(ang), 0, float(args[0]))
        elif cmd in ("subir", "bajar"):
            self._need_flying(cmd)
            self._move(0, 0, 1 if cmd == "subir" else -1, float(args[0]))
        elif cmd == "rotar":
            self._need_flying(cmd)
            self.heading = (self.heading + float(args[0])) % 360
        elif cmd in ("ir_a", "navegar"):
            self._need_flying(cmd)
            tx, ty = float(args[0]), float(args[1])
            self._spend(math.hypot(tx - self.x, ty - self.y))
            self.x, self.y = tx, ty
        elif cmd == "waypoint":
            self.waypoints.append((float(args[0]), float(args[1])))
        elif cmd == "acelerar":
            self.speed = float(args[0])
        elif cmd in ("frenar", "detener"):
            self.speed = 0.0
        elif cmd == "orbitar":
            self._need_flying(cmd)
            self._spend(2 * math.pi * float(args[0]))
        elif cmd == "tomar_foto":
            self._need_flying(cmd)
            self.photos += 1
            label = f" '{args[0]}'" if args else ""
            self.log(f"[DRON] foto #{self.photos}{label} en ({self.x:.1f}, {self.y:.1f})")
            return
        elif cmd == "cargar":
            if self.flying:
                raise DroneError("Solo se puede cargar la batería en tierra")
            self.battery = 100.0
        elif cmd in ("transmitir", "enviar_datos"):
            self.log(f"[DRON] transmitiendo -> {self.fmt(args[0])}")
            return
        # comandos sin efecto físico (cámara, alarma, IA, misión...) solo se registran
        shown = " ".join(x for x in (cmd, direction, ", ".join(self.fmt(a) for a in args)) if x)
        self.log(f"[DRON] {shown:<22} | {self.status()}")

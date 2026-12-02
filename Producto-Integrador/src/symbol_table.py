"""
symbol_table.py - Tabla de símbolos con alcances (scopes) anidados.

Cada alcance es un diccionario nombre -> Symbol. La búsqueda va del alcance
más interno al global, por lo que una variable local puede ocultar
(shadowing) a una global del mismo nombre.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Symbol:
    name: str
    kind: str                  # 'variable' | 'parametro' | 'funcion'
    type: str                  # tipo de la variable o tipo de retorno de la función
    scope: str                 # nombre del alcance donde se declaró
    level: int                 # 0 = global, 1+ = local
    line: int
    column: int
    params: List[tuple] = field(default_factory=list)   # [(tipo, nombre)] en funciones

    def describe(self) -> str:
        if self.kind == "funcion":
            ps = ", ".join(f"{t} {n}" for t, n in self.params)
            return f"{self.name}({ps}) -> {self.type}"
        return f"{self.name} : {self.type}"


class SymbolTable:
    def __init__(self):
        self.scopes: List[Dict[str, Symbol]] = [{}]
        self.scope_names: List[str] = ["global"]
        self.history: List[Symbol] = []     # todos los símbolos declarados (para reportes)

    @property
    def level(self) -> int:
        return len(self.scopes) - 1

    @property
    def current_scope_name(self) -> str:
        return self.scope_names[-1]

    def enter_scope(self, name: str) -> None:
        self.scopes.append({})
        self.scope_names.append(name)

    def exit_scope(self) -> None:
        self.scopes.pop()
        self.scope_names.pop()

    def declare(self, symbol: Symbol) -> Optional[Symbol]:
        """Declara en el alcance actual. Devuelve el símbolo previo si ya existía ahí."""
        previous = self.scopes[-1].get(symbol.name)
        if previous is not None:
            return previous
        self.scopes[-1][symbol.name] = symbol
        self.history.append(symbol)
        return None

    def lookup(self, name: str) -> Optional[Symbol]:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def format(self) -> str:
        """Tabla de texto con todos los símbolos declarados durante el análisis."""
        rows = [("Nombre", "Categoría", "Tipo", "Alcance", "Línea")]
        for s in self.history:
            tipo = s.describe().split(" -> ")[-1] if s.kind == "funcion" else s.type
            name = s.describe().split(" -> ")[0] if s.kind == "funcion" else s.name
            rows.append((name, s.kind, tipo, s.scope, str(s.line)))
        widths = [max(len(r[i]) for r in rows) for i in range(5)]
        lines = []
        for i, r in enumerate(rows):
            lines.append("  ".join(c.ljust(widths[j]) for j, c in enumerate(r)).rstrip())
            if i == 0:
                lines.append("  ".join("-" * w for w in widths))
        return "\n".join(lines)

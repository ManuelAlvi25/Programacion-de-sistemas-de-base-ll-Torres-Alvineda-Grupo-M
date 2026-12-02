"""
ast_nodes.py - Nodos del Árbol de Sintaxis Abstracta (AST) de DroneScript.

Cada nodo guarda línea y columna para que el análisis semántico y el
intérprete reporten errores con ubicación exacta. Las expresiones reciben
el atributo `tipo` durante el análisis semántico (AST anotado).
"""

from dataclasses import dataclass, fields
from typing import List, Optional, Any


class ASTNode:
    """Clase base de todos los nodos."""


class Expr(ASTNode):
    """Base de expresiones. `tipo` lo asigna el analizador semántico."""
    tipo: Optional[str] = None


# ===================== PROGRAMA Y DECLARACIONES =====================

@dataclass
class Program(ASTNode):
    declarations: List[ASTNode]
    line: int = 1
    column: int = 1


@dataclass
class Param(ASTNode):
    param_type: str
    name: str
    line: int = 0
    column: int = 0


@dataclass
class Block(ASTNode):
    statements: List[ASTNode]
    line: int = 0
    column: int = 0


@dataclass
class FuncDecl(ASTNode):
    name: str
    params: List[Param]
    return_type: str          # 'entero' | 'decimal' | 'texto' | 'booleano' | 'vacio'
    body: Block
    line: int = 0
    column: int = 0


# ============================ SENTENCIAS ============================

@dataclass
class VarDecl(ASTNode):
    var_type: str
    name: str
    init: Optional[Expr]
    line: int = 0
    column: int = 0


@dataclass
class Assign(ASTNode):
    name: str
    value: Expr
    line: int = 0
    column: int = 0


@dataclass
class If(ASTNode):
    condition: Expr
    then_block: Block
    else_branch: Optional[ASTNode]   # Block, If (sino si ...) o None
    line: int = 0
    column: int = 0


@dataclass
class While(ASTNode):
    condition: Expr
    body: Block
    line: int = 0
    column: int = 0


@dataclass
class Repeat(ASTNode):
    """repetir <expr> veces { ... }"""
    count: Expr
    body: Block
    line: int = 0
    column: int = 0


@dataclass
class For(ASTNode):
    """para i desde <expr> hasta <expr> { ... }"""
    var: str
    start: Expr
    end: Expr
    body: Block
    line: int = 0
    column: int = 0


@dataclass
class Return(ASTNode):
    value: Optional[Expr]
    line: int = 0
    column: int = 0


@dataclass
class Print(ASTNode):
    args: List[Expr]
    line: int = 0
    column: int = 0


@dataclass
class DroneCommand(ASTNode):
    """Comando del dominio: despegar; mover norte 10; ir_a(3, 4); ..."""
    command: str
    direction: Optional[str]
    args: List[Expr]
    line: int = 0
    column: int = 0


@dataclass
class ExprStmt(ASTNode):
    expr: Expr
    line: int = 0
    column: int = 0


# ============================ EXPRESIONES ===========================

@dataclass
class BinaryOp(Expr):
    left: Expr
    op: str
    right: Expr
    line: int = 0
    column: int = 0


@dataclass
class UnaryOp(Expr):
    op: str
    operand: Expr
    line: int = 0
    column: int = 0


@dataclass
class Literal(Expr):
    value: Any
    lit_type: str             # tipo del literal en DroneScript
    line: int = 0
    column: int = 0


@dataclass
class Variable(Expr):
    name: str
    line: int = 0
    column: int = 0


@dataclass
class Call(Expr):
    name: str
    args: List[Expr]
    line: int = 0
    column: int = 0


@dataclass
class SensorRead(Expr):
    """Lectura de un sensor del dron: nivel_bateria, sensor_distancia, ..."""
    name: str
    line: int = 0
    column: int = 0


# ======================== IMPRESIÓN DEL ÁRBOL =======================

def _label(node: ASTNode) -> str:
    """Etiqueta de una línea para cada tipo de nodo."""
    n = type(node).__name__
    if isinstance(node, Program):
        return f"Program ({len(node.declarations)} declaraciones)"
    if isinstance(node, FuncDecl):
        ps = ", ".join(f"{p.param_type} {p.name}" for p in node.params)
        return f"FuncDecl {node.return_type} {node.name}({ps})"
    if isinstance(node, VarDecl):
        return f"VarDecl {node.var_type} {node.name}"
    if isinstance(node, Assign):
        return f"Assign {node.name}"
    if isinstance(node, For):
        return f"For {node.var}"
    if isinstance(node, DroneCommand):
        d = f" {node.direction}" if node.direction else ""
        return f"DroneCommand {node.command}{d}"
    if isinstance(node, BinaryOp):
        label = f"BinaryOp '{node.op}'"
    elif isinstance(node, UnaryOp):
        label = f"UnaryOp '{node.op}'"
    elif isinstance(node, Literal):
        v = f'"{node.value}"' if node.lit_type == "texto" else node.value
        if node.lit_type == "booleano":
            v = "verdadero" if node.value else "falso"
        label = f"Literal {v}"
    elif isinstance(node, Variable):
        label = f"Variable {node.name}"
    elif isinstance(node, Call):
        label = f"Call {node.name}()"
    elif isinstance(node, SensorRead):
        label = f"SensorRead {node.name}"
    else:
        return n
    tipo = getattr(node, "tipo", None)
    return f"{label} : {tipo}" if tipo else label


def _children(node: ASTNode):
    """Pares (nombre, hijo) en el orden de los campos del dataclass."""
    result = []
    for f in fields(node):
        if f.name in ("line", "column"):
            continue
        value = getattr(node, f.name)
        if isinstance(value, ASTNode):
            result.append((f.name, value))
        elif isinstance(value, list):
            result.extend((f.name, v) for v in value if isinstance(v, ASTNode))
    return result


def format_ast(node: ASTNode, prefix: str = "", is_last: bool = True, root: bool = True) -> str:
    """Devuelve el AST como árbol de texto (├── / └──)."""
    lines = [_label(node)] if root else [prefix + ("└── " if is_last else "├── ") + _label(node)]
    child_prefix = "" if root else prefix + ("    " if is_last else "│   ")
    kids = [c for _, c in _children(node) if not isinstance(c, Param)]
    for i, child in enumerate(kids):
        lines.append(format_ast(child, child_prefix, i == len(kids) - 1, root=False))
    return "\n".join(lines)

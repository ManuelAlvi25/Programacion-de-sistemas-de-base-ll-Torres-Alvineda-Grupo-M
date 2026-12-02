"""
semantic_analyzer.py - Análisis semántico de DroneScript.

Recorre el AST (patrón Visitor) y:
  * construye la tabla de símbolos con alcances (global, función, bloque);
  * verifica declaración, redeclaración y alcance de variables;
  * valida llamadas a funciones (existencia, número y tipo de argumentos);
  * verifica tipos en expresiones, asignaciones, condiciones y retornos;
  * valida los comandos del dron (dirección, número y tipo de argumentos).

Anota cada expresión con su tipo (expr.tipo) -> AST anotado.
Tipos: entero, decimal, texto, booleano, vacio. Un entero se promueve a
decimal donde se espera decimal; ninguna otra conversión es implícita.
"""

from typing import Optional, List
from src import ast_nodes as ast
from src.errors import ErrorReporter, Fase
from src.symbol_table import Symbol, SymbolTable
from src.drone import COMMANDS, SENSORS, DIRECTIONS

NUMERIC = ("entero", "decimal")
ERROR = None   # tipo desconocido tras un error: no se vuelve a reportar (evita cascadas)


def assignable(target: str, source: Optional[str]) -> bool:
    """¿Un valor de tipo `source` puede guardarse en algo de tipo `target`?"""
    return source is ERROR or target == source or (target == "decimal" and source == "entero")


def always_returns(node) -> bool:
    """¿Todas las rutas de ejecución de este nodo terminan en 'retornar'?"""
    if isinstance(node, ast.Return):
        return True
    if isinstance(node, ast.Block):
        return any(always_returns(s) for s in node.statements)
    if isinstance(node, ast.If):
        return (node.else_branch is not None and always_returns(node.then_block)
                and always_returns(node.else_branch))
    return False


class SemanticAnalyzer:
    def __init__(self, reporter: Optional[ErrorReporter] = None):
        self.reporter = reporter or ErrorReporter()
        self.table = SymbolTable()
        self.current_function: Optional[ast.FuncDecl] = None

    def error(self, node, message: str) -> None:
        self.reporter.report(Fase.SEMANTICO, node.line, node.column, message)

    # ============================ recorrido ============================

    def analyze(self, program: ast.Program) -> SymbolTable:
        # Pasada 1: declarar todas las funciones (permite recursión y llamar
        # a una función declarada más abajo en el archivo).
        for decl in program.declarations:
            if isinstance(decl, ast.FuncDecl):
                self.declare_function(decl)
        # Pasada 2: analizar sentencias y cuerpos de función en orden.
        for decl in program.declarations:
            self.visit(decl)
        return self.table

    def visit(self, node):
        return getattr(self, f"visit_{type(node).__name__}")(node)

    def declare_function(self, fn: ast.FuncDecl) -> None:
        sym = Symbol(fn.name, "funcion", fn.return_type, "global", 0, fn.line, fn.column,
                     [(p.param_type, p.name) for p in fn.params])
        prev = self.table.declare(sym)
        if prev:
            self.error(fn, f"La función '{fn.name}' ya fue declarada en la línea {prev.line}")

    def local_scope_name(self) -> str:
        """Un bloque dentro de una función hereda su nombre; en el nivel global se llama 'bloque'."""
        name = self.table.current_scope_name
        return "bloque" if name == "global" else name

    def visit_block(self, block: ast.Block) -> None:
        self.table.enter_scope(self.local_scope_name())
        for stmt in block.statements:
            self.visit(stmt)
        self.table.exit_scope()

    visit_Block = visit_block

    # =========================== declaraciones ===========================

    def visit_FuncDecl(self, fn: ast.FuncDecl) -> None:
        self.current_function = fn
        self.table.enter_scope(fn.name)
        for p in fn.params:
            prev = self.table.declare(Symbol(p.name, "parametro", p.param_type, fn.name, 1, p.line, p.column))
            if prev:
                self.error(p, f"Parámetro '{p.name}' repetido en la función '{fn.name}'")
        for stmt in fn.body.statements:      # el cuerpo comparte el alcance de los parámetros
            self.visit(stmt)
        self.table.exit_scope()
        if fn.return_type != "vacio" and not always_returns(fn.body):
            self.error(fn, f"La función '{fn.name}' debe retornar {fn.return_type} en todos los caminos")
        self.current_function = None

    def visit_VarDecl(self, node: ast.VarDecl) -> None:
        if node.init is not None:
            t = self.expr(node.init)
            if not assignable(node.var_type, t):
                self.error(node.init, f"No se puede inicializar '{node.name}' ({node.var_type}) con un valor {t}")
        existing = self.table.lookup(node.name)
        if existing and existing.kind == "funcion":
            self.error(node, f"'{node.name}' ya es el nombre de una función")
            return
        sym = Symbol(node.name, "variable", node.var_type, self.table.current_scope_name,
                     self.table.level, node.line, node.column)
        prev = self.table.declare(sym)
        if prev:
            self.error(node, f"La variable '{node.name}' ya fue declarada en este alcance (línea {prev.line})")

    # ============================ sentencias ============================

    def visit_Assign(self, node: ast.Assign) -> None:
        value_type = self.expr(node.value)
        if node.name in SENSORS:
            self.error(node, f"No se puede asignar al sensor '{node.name}': es de solo lectura")
            return
        sym = self.table.lookup(node.name)
        if sym is None:
            self.error(node, f"Variable '{node.name}' no declarada (declárela con un tipo, p. ej. 'entero {node.name} = ...;')")
        elif sym.kind == "funcion":
            self.error(node, f"No se puede asignar un valor a la función '{node.name}'")
        elif not assignable(sym.type, value_type):
            self.error(node.value, f"No se puede asignar un valor {value_type} a '{node.name}' de tipo {sym.type}")

    def check_condition(self, expr, keyword: str) -> None:
        t = self.expr(expr)
        if t is not ERROR and t != "booleano":
            self.error(expr, f"La condición de '{keyword}' debe ser booleano, se encontró {t}")

    def visit_If(self, node: ast.If) -> None:
        self.check_condition(node.condition, "si")
        self.visit_block(node.then_block)
        if node.else_branch is not None:
            self.visit(node.else_branch)

    def visit_While(self, node: ast.While) -> None:
        self.check_condition(node.condition, "mientras")
        self.visit_block(node.body)

    def visit_Repeat(self, node: ast.Repeat) -> None:
        t = self.expr(node.count)
        if t is not ERROR and t != "entero":
            self.error(node.count, f"'repetir' necesita un número entero de veces, se encontró {t}")
        self.visit_block(node.body)

    def visit_For(self, node: ast.For) -> None:
        for e, part in ((node.start, "desde"), (node.end, "hasta")):
            t = self.expr(e)
            if t is not ERROR and t != "entero":
                self.error(e, f"El límite '{part}' del ciclo 'para' debe ser entero, se encontró {t}")
        # la variable del ciclo vive solo dentro del ciclo
        self.table.enter_scope(self.local_scope_name())
        self.table.declare(Symbol(node.var, "variable", "entero", self.table.current_scope_name,
                                  self.table.level, node.line, node.column))
        for stmt in node.body.statements:
            self.visit(stmt)
        self.table.exit_scope()

    def visit_Return(self, node: ast.Return) -> None:
        fn = self.current_function
        t = self.expr(node.value) if node.value is not None else "vacio"
        if fn is None:
            self.error(node, "'retornar' solo puede usarse dentro de una función")
        elif fn.return_type == "vacio" and node.value is not None:
            self.error(node, f"La función '{fn.name}' es vacio y no debe retornar un valor")
        elif fn.return_type != "vacio" and node.value is None:
            self.error(node, f"La función '{fn.name}' debe retornar un valor {fn.return_type}")
        elif not assignable(fn.return_type, t):
            self.error(node.value, f"Tipo de retorno incorrecto: '{fn.name}' debe retornar {fn.return_type}, se encontró {t}")

    def visit_Print(self, node: ast.Print) -> None:
        for arg in node.args:
            self.expr(arg)

    def visit_DroneCommand(self, node: ast.DroneCommand) -> None:
        spec = COMMANDS[node.command]
        if spec.needs_direction and node.direction is None:
            dirs = ", ".join(DIRECTIONS)
            self.error(node, f"El comando '{node.command}' necesita una dirección ({dirs})")
        if not spec.needs_direction and node.direction is not None:
            self.error(node, f"El comando '{node.command}' no acepta dirección ('{node.direction}')")
        n = len(node.args)
        if not spec.min_args <= n <= len(spec.params):
            if spec.min_args == len(spec.params):
                esperado = f"{len(spec.params)}"
            else:
                esperado = f"entre {spec.min_args} y {len(spec.params)}"
            self.error(node, f"El comando '{node.command}' espera {esperado} argumento(s), se recibieron {n}")
        for arg, expected in zip(node.args, spec.params):
            t = self.expr(arg)
            if expected != "cualquiera" and not assignable(expected, t):
                self.error(arg, f"Argumento de '{node.command}' debe ser {expected}, se encontró {t}")
        for arg in node.args[len(spec.params):]:
            self.expr(arg)

    def visit_ExprStmt(self, node: ast.ExprStmt) -> None:
        if isinstance(node.expr, ast.Call):
            self.call(node.expr, as_statement=True)
        else:
            self.expr(node.expr)
            self.error(node, "La expresión no tiene efecto: solo una llamada a función puede usarse como sentencia")

    # ============================ expresiones ============================

    def expr(self, node) -> Optional[str]:
        """Calcula, anota y devuelve el tipo de una expresión."""
        node.tipo = getattr(self, f"type_{type(node).__name__}")(node)
        return node.tipo

    def type_Literal(self, node: ast.Literal):
        return node.lit_type

    def type_SensorRead(self, node: ast.SensorRead):
        return SENSORS[node.name]

    def type_Variable(self, node: ast.Variable):
        sym = self.table.lookup(node.name)
        if sym is None:
            self.error(node, f"Variable '{node.name}' no declarada")
            return ERROR
        if sym.kind == "funcion":
            self.error(node, f"'{node.name}' es una función: use '{node.name}(...)' para llamarla")
            return ERROR
        return sym.type

    def type_Call(self, node: ast.Call):
        return self.call(node, as_statement=False)

    def call(self, node: ast.Call, as_statement: bool):
        arg_types = [self.expr(a) for a in node.args]
        sym = self.table.lookup(node.name)
        if sym is None:
            self.error(node, f"Función '{node.name}' no declarada")
            return ERROR
        if sym.kind != "funcion":
            self.error(node, f"'{node.name}' es una variable de tipo {sym.type}, no una función")
            return ERROR
        if len(arg_types) != len(sym.params):
            self.error(node, f"La función '{node.name}' espera {len(sym.params)} argumento(s), se recibieron {len(arg_types)}")
        else:
            for arg, t, (ptype, pname) in zip(node.args, arg_types, sym.params):
                if not assignable(ptype, t):
                    self.error(arg, f"El argumento '{pname}' de '{node.name}' debe ser {ptype}, se encontró {t}")
        if sym.type == "vacio" and not as_statement:
            self.error(node, f"La función '{node.name}' es vacio: no retorna un valor para usar en una expresión")
            return ERROR
        node.tipo = sym.type
        return sym.type

    def type_UnaryOp(self, node: ast.UnaryOp):
        t = self.expr(node.operand)
        if t is ERROR:
            return ERROR
        if node.op == "-":
            if t in NUMERIC:
                return t
            self.error(node, f"El operador '-' requiere un número, se encontró {t}")
        else:  # '!'
            if t == "booleano":
                return t
            self.error(node, f"El operador '!' requiere booleano, se encontró {t}")
        return ERROR

    def type_BinaryOp(self, node: ast.BinaryOp):
        lt, rt, op = self.expr(node.left), self.expr(node.right), node.op
        if lt is ERROR or rt is ERROR:
            return ERROR
        if op in ("+", "-", "*", "/", "%"):
            if lt in NUMERIC and rt in NUMERIC:
                return "decimal" if "decimal" in (lt, rt) else "entero"
            if op == "+" and lt == rt == "texto":
                return "texto"
            verbo = {"+": "sumar", "-": "restar", "*": "multiplicar", "/": "dividir", "%": "obtener el módulo de"}[op]
            self.error(node, f"Operación inválida: no se puede {verbo} {lt} y {rt}")
            return ERROR
        if op in ("<", ">", "<=", ">="):
            if lt in NUMERIC and rt in NUMERIC:
                return "booleano"
            self.error(node, f"El operador '{op}' compara números, se encontró {lt} y {rt}")
            return ERROR
        if op in ("==", "!="):
            if lt == rt or (lt in NUMERIC and rt in NUMERIC):
                return "booleano"
            self.error(node, f"No se puede comparar {lt} con {rt} usando '{op}'")
            return ERROR
        # && ||
        if lt == rt == "booleano":
            return "booleano"
        self.error(node, f"El operador '{op}' requiere booleanos, se encontró {lt} y {rt}")
        return ERROR

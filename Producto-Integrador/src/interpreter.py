"""
interpreter.py - Intérprete directo del AST de DroneScript (patrón Visitor).

Recibe el AST ya validado por el análisis semántico y lo ejecuta:
  * entornos encadenados (Environment) para alcance global, de función y de bloque;
  * llamadas a funciones con paso por valor y recursión;
  * comandos del dron ejecutados sobre un DroneSimulator determinista.

Errores en tiempo de ejecución (división por cero, mover sin despegar,
batería agotada, recursión infinita...) detienen el programa y se
reportan con la fase EJECUCION, línea y columna.
"""

import sys
from typing import Any, Dict, Optional, Callable, List
from src import ast_nodes as ast
from src.errors import ErrorReporter, Fase
from src.drone import DroneSimulator, DroneError

MAX_CALL_DEPTH = 200          # protege contra recursión infinita
MAX_LOOP_ITERATIONS = 100_000  # protege contra ciclos infinitos

DEFAULTS = {"entero": 0, "decimal": 0.0, "texto": "", "booleano": False}


class RuntimeErrorDS(Exception):
    def __init__(self, node, message: str):
        super().__init__(message)
        self.node, self.message = node, message


class ReturnSignal(Exception):
    """Transporta el valor de 'retornar' hasta la llamada que lo espera."""
    def __init__(self, value):
        self.value = value


class Environment:
    def __init__(self, parent: Optional["Environment"] = None):
        self.values: Dict[str, Any] = {}
        self.types: Dict[str, str] = {}
        self.parent = parent

    def define(self, name: str, var_type: str, value: Any) -> None:
        self.values[name] = coerce(var_type, value)
        self.types[name] = var_type

    def find(self, name: str) -> "Environment":
        env = self
        while env is not None:
            if name in env.values:
                return env
            env = env.parent
        raise KeyError(name)   # no ocurre: el semántico ya validó las variables

    def get(self, name: str) -> Any:
        return self.find(name).values[name]

    def set(self, name: str, value: Any) -> None:
        env = self.find(name)
        env.values[name] = coerce(env.types[name], value)


def coerce(var_type: str, value: Any) -> Any:
    """Promoción entero -> decimal al guardar en una variable decimal."""
    return float(value) if var_type == "decimal" else value


def format_value(value: Any) -> str:
    """Representación de valores al estilo DroneScript."""
    if isinstance(value, bool):
        return "verdadero" if value else "falso"
    if isinstance(value, float):
        return f"{round(value, 6):.6f}".rstrip("0").rstrip(".") if not value.is_integer() else f"{value:.1f}"
    return str(value)


class Interpreter:
    def __init__(self, reporter: Optional[ErrorReporter] = None,
                 output: Optional[Callable[[str], None]] = None):
        self.reporter = reporter or ErrorReporter()
        self.lines: List[str] = []
        self._echo = output
        self.globals = Environment()
        self.functions: Dict[str, ast.FuncDecl] = {}
        self.drone = DroneSimulator(self.write, format_value)
        self.depth = 0

    def write(self, text: str) -> None:
        self.lines.append(text)
        if self._echo:
            self._echo(text)

    # ============================ ejecución ============================

    def run(self, program: ast.Program) -> bool:
        """Ejecuta el programa. Devuelve True si terminó sin error de ejecución."""
        old_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(old_limit, 20_000))
        try:
            for decl in program.declarations:
                if isinstance(decl, ast.FuncDecl):
                    self.functions[decl.name] = decl
            for decl in program.declarations:
                if not isinstance(decl, ast.FuncDecl):
                    self.execute(decl, self.globals)
            return True
        except RuntimeErrorDS as e:
            self.reporter.report(Fase.EJECUCION, e.node.line, e.node.column, e.message)
            return False
        finally:
            sys.setrecursionlimit(old_limit)

    def execute(self, node, env: Environment) -> None:
        getattr(self, f"exec_{type(node).__name__}")(node, env)

    def exec_block(self, statements, env: Environment) -> None:
        for stmt in statements:
            self.execute(stmt, env)

    def exec_Block(self, node: ast.Block, env: Environment) -> None:
        self.exec_block(node.statements, Environment(env))

    def exec_VarDecl(self, node: ast.VarDecl, env: Environment) -> None:
        value = self.eval(node.init, env) if node.init is not None else DEFAULTS[node.var_type]
        env.define(node.name, node.var_type, value)

    def exec_Assign(self, node: ast.Assign, env: Environment) -> None:
        env.set(node.name, self.eval(node.value, env))

    def exec_If(self, node: ast.If, env: Environment) -> None:
        if self.eval(node.condition, env):
            self.exec_Block(node.then_block, env)
        elif node.else_branch is not None:
            self.execute(node.else_branch, env)

    def check_loop(self, node, count: int) -> None:
        if count > MAX_LOOP_ITERATIONS:
            raise RuntimeErrorDS(node, f"Ciclo detenido tras {MAX_LOOP_ITERATIONS} iteraciones (¿ciclo infinito?)")

    def exec_While(self, node: ast.While, env: Environment) -> None:
        count = 0
        while self.eval(node.condition, env):
            count += 1
            self.check_loop(node, count)
            self.exec_Block(node.body, env)

    def exec_Repeat(self, node: ast.Repeat, env: Environment) -> None:
        times = self.eval(node.count, env)
        if times < 0:
            raise RuntimeErrorDS(node.count, f"'repetir' recibió un número negativo de veces ({times})")
        self.check_loop(node, times)
        for _ in range(times):
            self.exec_Block(node.body, env)

    def exec_For(self, node: ast.For, env: Environment) -> None:
        start, end = self.eval(node.start, env), self.eval(node.end, env)
        self.check_loop(node, end - start)
        step = 1 if end >= start else -1
        for i in range(start, end + step, step):
            loop_env = Environment(env)
            loop_env.define(node.var, "entero", i)
            self.exec_block(node.body.statements, loop_env)

    def exec_Return(self, node: ast.Return, env: Environment) -> None:
        raise ReturnSignal(self.eval(node.value, env) if node.value is not None else None)

    def exec_Print(self, node: ast.Print, env: Environment) -> None:
        self.write(" ".join(format_value(self.eval(a, env)) for a in node.args))

    def exec_DroneCommand(self, node: ast.DroneCommand, env: Environment) -> None:
        args = [self.eval(a, env) for a in node.args]
        try:
            self.drone.execute(node.command, node.direction, args)
        except DroneError as e:
            raise RuntimeErrorDS(node, str(e))

    def exec_ExprStmt(self, node: ast.ExprStmt, env: Environment) -> None:
        self.eval(node.expr, env)

    # =========================== expresiones ===========================

    def eval(self, node, env: Environment) -> Any:
        return getattr(self, f"eval_{type(node).__name__}")(node, env)

    def eval_Literal(self, node: ast.Literal, env):
        return node.value

    def eval_Variable(self, node: ast.Variable, env: Environment):
        return env.get(node.name)

    def eval_SensorRead(self, node: ast.SensorRead, env):
        return self.drone.read(node.name)

    def eval_UnaryOp(self, node: ast.UnaryOp, env: Environment):
        value = self.eval(node.operand, env)
        return -value if node.op == "-" else not value

    def eval_BinaryOp(self, node: ast.BinaryOp, env: Environment):
        op = node.op
        if op == "&&":   # evaluación en cortocircuito
            return bool(self.eval(node.left, env)) and bool(self.eval(node.right, env))
        if op == "||":
            return bool(self.eval(node.left, env)) or bool(self.eval(node.right, env))
        a, b = self.eval(node.left, env), self.eval(node.right, env)
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op in ("/", "%"):
            if b == 0:
                raise RuntimeErrorDS(node, "División por cero" if op == "/" else "Módulo por cero")
            both_int = isinstance(a, int) and isinstance(b, int)
            if op == "/":
                return int(a / b) if both_int else a / b      # entero / entero trunca (como en C)
            return a - b * int(a / b) if both_int else a % b  # el signo sigue al dividendo
        return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b, "==": a == b, "!=": a != b}[op]

    def eval_Call(self, node: ast.Call, env: Environment):
        fn = self.functions[node.name]
        args = [self.eval(a, env) for a in node.args]
        self.depth += 1
        if self.depth > MAX_CALL_DEPTH:
            self.depth = 0
            raise RuntimeErrorDS(node, f"Desbordamiento de pila: más de {MAX_CALL_DEPTH} llamadas anidadas a funciones")
        call_env = Environment(self.globals)      # alcance léxico: la función ve las globales
        for p, value in zip(fn.params, args):
            call_env.define(p.name, p.param_type, value)
        try:
            self.exec_block(fn.body.statements, call_env)
            result = None
        except ReturnSignal as r:
            result = r.value
        finally:
            self.depth = max(self.depth - 1, 0)
        return coerce(fn.return_type, result) if result is not None else None

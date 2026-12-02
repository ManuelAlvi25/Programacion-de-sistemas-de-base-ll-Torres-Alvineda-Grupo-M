"""
main.py - Punto de entrada del compilador DroneScript.

Pipeline:  código .drs -> LEXER -> PARSER (AST) -> SEMÁNTICO (AST anotado +
tabla de símbolos) -> INTÉRPRETE (ejecución sobre el dron simulado).

Cada fase acumula sus errores en un ErrorReporter común; si una fase termina
con errores, el pipeline se detiene antes de la siguiente.
"""

import sys
import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

if __package__ in (None, ""):          # permite también: python src/main.py archivo.drs
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.lexer import DroneLexer
from src.parser import DroneParser
from src.semantic_analyzer import SemanticAnalyzer
from src.interpreter import Interpreter
from src.errors import ErrorReporter, Fase
from src.ast_nodes import format_ast, Program
from src.symbol_table import SymbolTable
from src.tokens import Token


# ========================= formatos de tokens (fase 1) =========================

def format_output_table(tokens: list) -> str:
    """Tabla ASCII de tokens."""
    headers, widths = ["TYPE", "LEXEME", "LINE", "COL", "CATEGORY"], [12, 20, 6, 5, 22]
    rows = [" | ".join(h.ljust(w) for h, w in zip(headers, widths)), "-" * 80]
    for t in tokens:
        lexeme = t.lexeme[:18].replace("\n", "\\n").replace("\t", "\\t")
        cells = [t.type.name, lexeme, str(t.line), str(t.column), t.category.name]
        rows.append(" | ".join(c.ljust(w) for c, w in zip(cells, widths)))
    return "\n".join(rows)


def format_output_json(tokens: list) -> str:
    return json.dumps([t.to_dict() for t in tokens], indent=2, ensure_ascii=False)


def format_output_simple(tokens: list) -> str:
    return "\n".join(t.to_simple_string() for t in tokens)


TOKEN_FORMATS = {"table": format_output_table, "json": format_output_json, "simple": format_output_simple}


# ================================== pipeline ==================================

@dataclass
class CompileResult:
    tokens: List[Token] = field(default_factory=list)
    ast: Optional[Program] = None
    symbols: Optional[SymbolTable] = None
    output: List[str] = field(default_factory=list)
    reporter: ErrorReporter = field(default_factory=ErrorReporter)
    last_phase: str = Fase.LEXICO      # última fase que llegó a ejecutarse

    @property
    def ok(self) -> bool:
        return not self.reporter.has_errors()


def compile_source(source: str, filename: str = "<entrada>", execute: bool = True,
                   echo=None) -> CompileResult:
    """Ejecuta todas las fases sobre `source`. `echo` recibe la salida del programa en vivo."""
    result = CompileResult(reporter=ErrorReporter(source))
    rep = result.reporter

    # Fase 1: léxico
    tokens, lex_errors = DroneLexer(source, filename).tokenize()
    result.tokens = tokens
    rep.add_lexer_errors(lex_errors)
    if rep.has_errors():
        return result

    # Fase 2: sintáctico
    result.last_phase = Fase.SINTAXIS
    result.ast = DroneParser(tokens, rep).parse()
    if rep.has_errors():
        return result

    # Fase 3: semántico
    result.last_phase = Fase.SEMANTICO
    result.symbols = SemanticAnalyzer(rep).analyze(result.ast)
    if rep.has_errors() or not execute:
        return result

    # Fase 4: ejecución
    result.last_phase = Fase.EJECUCION
    interpreter = Interpreter(rep, echo)
    interpreter.run(result.ast)
    result.output = interpreter.lines
    return result


# ==================================== CLI ====================================

def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="DroneScript - compilador e intérprete para el lenguaje de control de drones",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Ejemplos:
  python src/main.py tests/valid/mision_completa.drs
  python src/main.py examples/hola_dron.drs --ast --symbols
  python src/main.py tests/valid/factorial.drs --tokens --format json
  python src/main.py tests/invalid/semantic_errors.drs
  python tests/test_runner.py""")
    ap.add_argument("file", help="archivo .drs a compilar y ejecutar")
    ap.add_argument("--tokens", action="store_true", help="mostrar la lista de tokens (fase léxica)")
    ap.add_argument("--format", choices=TOKEN_FORMATS, default="table", help="formato de --tokens")
    ap.add_argument("--ast", action="store_true", help="mostrar el AST anotado con tipos")
    ap.add_argument("--symbols", action="store_true", help="mostrar la tabla de símbolos")
    ap.add_argument("--check", action="store_true", help="solo analizar (no ejecutar)")
    ap.add_argument("--quiet", action="store_true", help="mostrar solo la salida del programa y los errores")
    ap.add_argument("--output", help="guardar el reporte completo en un archivo")
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_arg_parser().parse_args(argv)
    path = Path(args.file)
    if not path.exists():
        print(f"Error: archivo no encontrado: {args.file}", file=sys.stderr)
        return 2
    if path.suffix != ".drs":
        print(f"Error: extensión inválida. Se espera .drs, se encontró '{path.suffix}'", file=sys.stderr)
        return 2
    source = path.read_text(encoding="utf-8")

    report: List[str] = []

    def out(text: str = "") -> None:
        report.append(text)
        print(text)

    def header(title: str) -> None:
        if not args.quiet:
            out(f"\n=== {title} ===")

    def info(text: str) -> None:
        if not args.quiet:
            out(text)

    live = []   # la salida del programa se imprime después del encabezado de ejecución
    result = compile_source(source, str(path), execute=not args.check, echo=live.append)
    rep, phase = result.reporter, result.last_phase

    info(f"DroneScript · compilando {path.as_posix()}")
    header("ANÁLISIS LÉXICO")
    info(f"Tokens generados: {len(result.tokens)}")
    if args.tokens:
        out(TOKEN_FORMATS[args.format](result.tokens))

    if phase != Fase.LEXICO:
        header("ANÁLISIS SINTÁCTICO")
        if rep.has_errors(Fase.SINTAXIS):
            info("Errores de sintaxis detectados.")
        else:
            info(f"AST construido: Program con {len(result.ast.declarations)} declaraciones")

    if phase in (Fase.SEMANTICO, Fase.EJECUCION):
        header("ANÁLISIS SEMÁNTICO")
        if args.symbols or not args.quiet:
            out("Tabla de símbolos:")
            out(result.symbols.format())
        info("Verificación de tipos y alcance: " + ("ERRORES" if rep.has_errors(Fase.SEMANTICO) else "OK"))
    if args.ast and result.ast is not None:
        out("\nAST anotado:")
        out(format_ast(result.ast))

    if phase == Fase.EJECUCION:
        header("EJECUCIÓN")
        for line in live:
            out(line)

    if rep.has_errors():
        out("")
        out(rep.format())
        n = rep.count()
        out(f"\n{'Ejecución detenida' if phase == Fase.EJECUCION else 'Compilación fallida'} "
            f"con {n} error{'es' if n != 1 else ''}.")
        code = 1
    else:
        info("\nPrograma terminado correctamente. Código de salida: 0" if phase == Fase.EJECUCION
             else "\nAnálisis completado sin errores.")
        code = 0

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(report) + "\n", encoding="utf-8")
        print(f"Reporte guardado en: {args.output}")
    return code


if __name__ == "__main__":
    sys.exit(main())

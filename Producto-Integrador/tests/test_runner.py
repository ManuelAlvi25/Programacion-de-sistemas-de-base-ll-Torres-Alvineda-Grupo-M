"""
test_runner.py - Suite de pruebas del compilador DroneScript.

  tests/valid/*.drs    deben compilar y ejecutarse sin errores; si existe
                       <nombre>.expected, la salida debe coincidir exactamente.
  tests/invalid/*.drs  deben fallar en la fase indicada en su encabezado:
                           // ESPERA: SEMANTICO
                           // - fragmento del 1er error esperado
                           // - fragmento del 2do error esperado
                       Se verifica la fase, la cantidad y el orden de los errores.
  tests/lexer/*.drs    solo análisis léxico, sin errores.
  examples/*.drs       deben compilar y ejecutarse sin errores.

Uso:
  python tests/test_runner.py              # ejecutar todo
  python tests/test_runner.py -v           # mostrar los errores de cada prueba
  python tests/test_runner.py --actualizar # regenerar los archivos .expected
"""

import sys
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.main import compile_source          # noqa: E402
from src.lexer import DroneLexer             # noqa: E402

HEADER_PHASE = re.compile(r"^//\s*ESPERA:\s*(\w+)", re.M)
HEADER_ERROR = re.compile(r"^//\s*-\s*(.+?)\s*$", re.M)


def check_valid(path: Path, update: bool):
    result = compile_source(path.read_text(encoding="utf-8"), str(path))
    if not result.ok:
        return False, "errores inesperados:\n" + result.reporter.format(with_context=False)
    expected_file = path.with_suffix(".expected")
    actual = "\n".join(result.output) + "\n"
    if update and path.parent.name == "valid":
        expected_file.write_text(actual, encoding="utf-8")
        return True, f"{len(result.output)} líneas guardadas en {expected_file.name}"
    if expected_file.exists():
        expected = expected_file.read_text(encoding="utf-8")
        if expected != actual:
            for i, (e, a) in enumerate(zip(expected.splitlines(), actual.splitlines()), 1):
                if e != a:
                    return False, f"salida distinta en la línea {i}:\n  esperado: {e}\n  obtenido: {a}"
            return False, f"se esperaban {len(expected.splitlines())} líneas, se obtuvieron {len(result.output)}"
        return True, f"salida verificada ({len(result.output)} líneas)"
    return True, f"ejecutó sin errores ({len(result.output)} líneas)"


def check_invalid(path: Path):
    source = path.read_text(encoding="utf-8")
    phase_match = HEADER_PHASE.search(source)
    if not phase_match:
        return False, "falta el encabezado '// ESPERA: <FASE>'"
    phase = phase_match.group(1)
    expected = HEADER_ERROR.findall(source)
    errors = compile_source(source, str(path)).reporter.errors
    if not errors:
        return False, f"se esperaban errores {phase} y no hubo ninguno"
    wrong = [e for e in errors if e.phase != phase]
    if wrong:
        return False, f"se esperaban errores {phase}, se obtuvo: {wrong[0]}"
    if len(errors) != len(expected):
        got = "\n    ".join(str(e) for e in errors)
        return False, f"se esperaban {len(expected)} errores, se obtuvieron {len(errors)}:\n    {got}"
    for i, (exp, err) in enumerate(zip(expected, errors), 1):
        if exp not in err.message:
            return False, f"error {i}: se esperaba «{exp}», se obtuvo «{err.message}»"
    return True, f"{len(errors)} error(es) {phase} detectados como se esperaba"


def check_lexer(path: Path):
    tokens, errors = DroneLexer(path.read_text(encoding="utf-8"), str(path)).tokenize()
    if errors.has_errors():
        return False, f"{errors.get_error_count()} errores léxicos inesperados"
    return True, f"{len(tokens)} tokens sin errores"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    verbose = "-v" in sys.argv
    update = "--actualizar" in sys.argv
    groups = [
        ("Programas válidos", sorted((ROOT / "tests/valid").glob("*.drs")), lambda p: check_valid(p, update)),
        ("Ejemplos", sorted((ROOT / "examples").glob("*.drs")), lambda p: check_valid(p, False)),
        ("Programas con errores", sorted((ROOT / "tests/invalid").glob("*.drs")), check_invalid),
        ("Solo léxico", sorted((ROOT / "tests/lexer").glob("*.drs")), check_lexer),
    ]
    passed = failed = 0
    for title, files, check in groups:
        print(f"\n{title}")
        print("-" * 72)
        for path in files:
            ok, detail = check(path)
            passed, failed = passed + ok, failed + (not ok)
            print(f"  [{'PASA' if ok else 'FALLA'}] {path.relative_to(ROOT).as_posix():<40} {detail.splitlines()[0]}")
            if (verbose or not ok) and len(detail.splitlines()) > 1:
                print("         " + "\n         ".join(detail.splitlines()[1:]))
    total = passed + failed
    print("\n" + "=" * 72)
    print(f"Resultado: {passed}/{total} pruebas pasaron" + ("" if not failed else f", {failed} fallaron"))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

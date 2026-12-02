"""
errors.py - Manejo de errores léxicos
Define tipos de error y clase para recolectar y reportar errores.
"""

from enum import Enum, auto
from dataclasses import dataclass
from typing import List, Optional


class ErrorType(Enum):
    """Tipos de errores léxicos posibles."""
    UNKNOWN_CHARACTER = auto()
    UNTERMINATED_STRING = auto()
    UNTERMINATED_COMMENT = auto()
    INVALID_ESCAPE_SEQUENCE = auto()
    INVALID_FLOAT_FORMAT = auto()


@dataclass
class LexerError:
    """
    Representa un error léxico encontrado durante el análisis.
    
    Atributos:
        error_type: ErrorType - tipo de error
        line: int - línea donde ocurrió
        column: int - columna donde ocurrió
        character: str - carácter/token problemático
        message: str - descripción del error
        context: str - línea de código con indicador
    """
    error_type: ErrorType
    line: int
    column: int
    character: str
    message: str
    context: str = ""
    
    def __str__(self) -> str:
        """Formato profesional del error."""
        result = f"\n[ERROR] {self.error_type.name}\n"
        result += f"Line {self.line}, Column {self.column}\n"
        result += f"Character: '{self.character}'\n"
        result += f"Message: {self.message}\n"
        if self.context:
            result += f"\nContext:\n{self.context}\n"
        return result


class ErrorCollector:
    """
    Recolecta y gestiona múltiples errores léxicos.
    Permite continuar análisis sin detener en primer error.
    """
    
    def __init__(self):
        """Inicializa recolector vacío."""
        self._errors: List[LexerError] = []
    
    def add_error(self, error_type: ErrorType, line: int, column: int,
                  character: str, message: str, context: str = "") -> None:
        """
        Agrega un error a la colección.
        
        Args:
            error_type: Tipo de error
            line: Línea del error
            column: Columna del error
            character: Carácter problemático
            message: Descripción del error
            context: Línea de código con contexto visual
        """
        error = LexerError(
            error_type=error_type,
            line=line,
            column=column,
            character=character,
            message=message,
            context=context
        )
        self._errors.append(error)
    
    def has_errors(self) -> bool:
        """Retorna True si hay errores acumulados."""
        return len(self._errors) > 0
    
    def get_all_errors(self) -> List[LexerError]:
        """Retorna lista de todos los errores."""
        return self._errors.copy()
    
    def get_error_count(self) -> int:
        """Retorna cantidad de errores."""
        return len(self._errors)
    
    def print_all_errors(self) -> None:
        """Imprime todos los errores en formato legible."""
        if not self.has_errors():
            return
        
        print("\n" + "="*50)
        print(f"LEXICAL ERRORS DETECTED ({self.get_error_count()})")
        print("="*50)
        
        for i, error in enumerate(self._errors, 1):
            print(f"\n[ERROR {i}] {error.error_type.name}")
            print(f"Line {error.line}, Column {error.column}")
            print(f"Character: '{error.character}'")
            print(f"Message: {error.message}")
            if error.context:
                print(f"\nContext:\n{error.context}")


# =====================================================================
# MANEJO UNIFICADO DE ERRORES (Fase 2): todas las fases del compilador
# =====================================================================

class Fase:
    """Nombres de las fases que pueden reportar errores."""
    LEXICO = "LEXICO"
    SINTAXIS = "SINTAXIS"
    SEMANTICO = "SEMANTICO"
    EJECUCION = "EJECUCION"


@dataclass
class CompilerError:
    """Error de cualquier fase con ubicación exacta."""
    phase: str
    line: int
    column: int
    message: str

    def __str__(self) -> str:
        return f"[{self.phase}] Línea {self.line}, Columna {self.column}: {self.message}"


class ErrorReporter:
    """
    Acumula errores de todas las fases. Cada fase reporta sin detenerse;
    el pipeline decide abortar cuando una fase termina con errores.
    """

    def __init__(self, source: str = ""):
        self.errors: List[CompilerError] = []
        self._lines = source.splitlines()

    def report(self, phase: str, line: int, column: int, message: str) -> None:
        self.errors.append(CompilerError(phase, line, column, message))

    def add_lexer_errors(self, collector: ErrorCollector) -> None:
        """Convierte los errores del lexer (semestre anterior) al formato unificado."""
        for e in collector.get_all_errors():
            self.report(Fase.LEXICO, e.line, e.column, e.message)

    def has_errors(self, phase: Optional[str] = None) -> bool:
        return any(phase is None or e.phase == phase for e in self.errors)

    def count(self, phase: Optional[str] = None) -> int:
        return sum(1 for e in self.errors if phase is None or e.phase == phase)

    def format(self, with_context: bool = True) -> str:
        """Texto de todos los errores, con la línea de código y un indicador '^'."""
        out = []
        for e in self.errors:
            out.append(str(e))
            if with_context and 1 <= e.line <= len(self._lines):
                code = self._lines[e.line - 1].replace("\t", " ")
                out.append(f"    {e.line:>3} | {code}")
                out.append(f"        | {' ' * max(e.column - 1, 0)}^")
        return "\n".join(out)

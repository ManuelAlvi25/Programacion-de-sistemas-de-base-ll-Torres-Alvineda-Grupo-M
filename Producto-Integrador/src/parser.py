"""
parser.py - Analizador Sintáctico Descendente Recursivo LL(1) de DroneScript.

Cada método parse_* corresponde a una producción de la gramática EBNF
(ver grammar/DroneScript.g4). La decisión se toma viendo solo el token
actual (y en un caso el siguiente: IDENT '=' para distinguir asignación),
por lo que no hay retroceso (backtracking).

Errores: se reportan con línea y columna y se recupera en modo pánico
(sincronización): se descartan tokens hasta ';' o hasta el inicio de la
siguiente sentencia, y el análisis continúa para detectar más errores.
"""

from typing import List, Optional
from src.tokens import Token, TokenType, TokenCategory
from src.errors import ErrorReporter, Fase
from src.drone import COMMANDS, SENSORS
from src.ast_nodes import (
    Program, FuncDecl, Param, Block, VarDecl, Assign, If, While, Repeat, For,
    Return, Print, DroneCommand, ExprStmt, BinaryOp, UnaryOp, Literal,
    Variable, Call, SensorRead, Expr, ASTNode,
)

TYPES = ("entero", "decimal", "texto", "booleano")

# Palabras que pueden iniciar una sentencia: puntos seguros para sincronizar.
STATEMENT_STARTS = set(TYPES) | {"si", "mientras", "repetir", "para", "retornar",
                                 "imprimir", "funcion"} | set(COMMANDS)


class ParseError(Exception):
    """Se lanza al encontrar un error; la atrapa el nivel de sentencia."""


class DroneParser:
    def __init__(self, tokens: List[Token], reporter: Optional[ErrorReporter] = None):
        self.tokens = list(tokens)
        last = tokens[-1] if tokens else None
        eof_line = last.line if last else 1
        eof_col = last.column + len(last.lexeme) if last else 1
        self.tokens.append(Token(TokenType.EOF, TokenCategory.UNKNOWN, "<fin de archivo>",
                                 None, eof_line, eof_col))
        self.pos = 0
        self.reporter = reporter or ErrorReporter()

    # =========================== utilidades ===========================

    @property
    def current(self) -> Token:
        return self.tokens[self.pos]

    def peek(self, offset: int = 1) -> Token:
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def at_end(self) -> bool:
        return self.current.type == TokenType.EOF

    def advance(self) -> Token:
        tok = self.current
        if not self.at_end():
            self.pos += 1
        return tok

    def check(self, lexeme: str) -> bool:
        """¿El token actual es exactamente este símbolo/palabra (y no un string)?"""
        tok = self.current
        return tok.lexeme == lexeme and tok.type not in (TokenType.STRING, TokenType.EOF)

    def match(self, *lexemes: str) -> Optional[Token]:
        for lx in lexemes:
            if self.check(lx):
                return self.advance()
        return None

    def expect(self, lexeme: str, context: str) -> Token:
        if self.check(lexeme):
            return self.advance()
        self.error(self.current, f"Se esperaba '{lexeme}' {context}, se encontró {self.describe(self.current)}")

    def expect_identifier(self, context: str) -> Token:
        if self.current.type == TokenType.IDENTIFIER:
            return self.advance()
        tok = self.current
        if tok.type == TokenType.KEYWORD:
            # se reporta y se usa como nombre para seguir analizando la sentencia sin cascada
            self.reporter.report(Fase.SINTAXIS, tok.line, tok.column,
                                 f"'{tok.lexeme}' es palabra reservada y no puede usarse como nombre {context}")
            return self.advance()
        self.error(tok, f"Se esperaba un identificador {context}, se encontró {self.describe(tok)}")

    @staticmethod
    def describe(tok: Token) -> str:
        if tok.type == TokenType.EOF:
            return "el fin de archivo"
        return f"'{tok.lexeme}'"

    def error(self, tok: Token, message: str):
        self.reporter.report(Fase.SINTAXIS, tok.line, tok.column, message)
        raise ParseError()

    def synchronize(self, start_pos: int) -> None:
        """
        Modo pánico: salta tokens hasta un punto seguro (después de ';',
        o antes de una palabra que inicia sentencia o de '}').
        Siempre avanza al menos un token para no ciclar en el mismo error.
        """
        if self.pos == start_pos:
            self.advance()
        while not self.at_end():
            if self.current.lexeme in STATEMENT_STARTS or self.check("}"):
                return
            tok = self.advance()
            if tok.lexeme == ";":
                return
            if tok.lexeme == "{" and tok.type == TokenType.DELIMITER:
                # se descarta el bloque completo para no generar errores en cascada
                depth = 1
                while depth and not self.at_end():
                    t = self.advance()
                    depth += (t.lexeme == "{") - (t.lexeme == "}")
                return

    # ============================ programa ============================

    def parse(self) -> Program:
        """programa -> declaracion* EOF"""
        decls = []
        while not self.at_end():
            node = self.parse_declaration()
            if node is not None:
                decls.append(node)
        return Program(decls)

    def parse_declaration(self) -> Optional[ASTNode]:
        """declaracion -> func_decl | sentencia   (con recuperación de errores)"""
        start = self.pos
        try:
            if self.check("funcion"):
                return self.parse_func_decl()
            if self.check("}"):
                self.error(self.current, "Llave '}' de cierre sin '{' de apertura")
            return self.parse_statement()
        except ParseError:
            self.synchronize(start)
            return None

    def parse_func_decl(self) -> FuncDecl:
        """func_decl -> 'funcion' tipo_retorno? IDENT '(' params? ')' bloque"""
        kw = self.advance()
        ret = "vacio"
        if self.current.lexeme in TYPES or self.check("vacio"):
            ret = self.advance().lexeme
        name = self.expect_identifier("para la función")
        self.expect("(", f"después del nombre de la función '{name.lexeme}'")
        params = []
        if not self.check(")"):
            params.append(self.parse_param())
            while self.match(","):
                params.append(self.parse_param())
        self.expect(")", f"para cerrar los parámetros de '{name.lexeme}'")
        body = self.parse_block(f"de la función '{name.lexeme}'")
        return FuncDecl(name.lexeme, params, ret, body, kw.line, kw.column)

    def parse_param(self) -> Param:
        """param -> tipo IDENT"""
        tok = self.current
        if tok.lexeme not in TYPES:
            self.error(tok, f"Se esperaba el tipo del parámetro (entero, decimal, texto, booleano), se encontró {self.describe(tok)}")
        self.advance()
        name = self.expect_identifier("para el parámetro")
        return Param(tok.lexeme, name.lexeme, tok.line, tok.column)

    def parse_block(self, context: str) -> Block:
        """bloque -> '{' sentencia* '}'"""
        open_tok = self.expect("{", f"para abrir el bloque {context}")
        stmts = []
        while not self.check("}") and not self.at_end():
            start = self.pos
            try:
                if self.check("funcion"):
                    self.error(self.current, "No se permiten funciones anidadas: declare 'funcion' fuera de bloques")
                stmts.append(self.parse_statement())
            except ParseError:
                self.synchronize(start)
        if self.at_end():
            self.error(self.current, f"Falta '}}' para cerrar el bloque {context} abierto en la línea {open_tok.line}")
        self.advance()
        return Block(stmts, open_tok.line, open_tok.column)

    # =========================== sentencias ===========================

    def parse_statement(self) -> ASTNode:
        """Despacho predictivo LL(1) por el token actual."""
        tok = self.current
        lx = tok.lexeme
        if tok.type == TokenType.KEYWORD:
            if lx in TYPES:
                return self.parse_var_decl()
            if lx == "si":
                return self.parse_if()
            if lx == "mientras":
                return self.parse_while()
            if lx == "repetir":
                return self.parse_repeat()
            if lx == "para":
                return self.parse_for()
            if lx == "retornar":
                return self.parse_return()
            if lx == "imprimir":
                return self.parse_print()
            if lx in COMMANDS:
                return self.parse_drone_command()
            if lx in SENSORS and self.peek().lexeme == "=":
                return self.parse_assign()          # el semántico reporta el error
            if lx == "sino":
                self.error(tok, "'sino' sin un 'si' previo")
            if lx not in SENSORS and lx not in ("verdadero", "falso"):
                self.error(tok, f"Palabra clave '{lx}' mal ubicada: no puede iniciar una sentencia")
        if tok.type == TokenType.IDENTIFIER and self.peek().lexeme == "=" and self.peek().type == TokenType.OPERATOR:
            return self.parse_assign()
        return self.parse_expr_stmt()

    def end_statement(self, what: str) -> None:
        if self.check(";"):
            self.advance()
            return
        prev = self.tokens[self.pos - 1]
        # el ';' faltante se reporta justo después del último token válido
        self.reporter.report(Fase.SINTAXIS, prev.line, prev.column + len(prev.lexeme),
                             f"Falta ';' al final de {what}")
        raise ParseError()

    def parse_var_decl(self) -> VarDecl:
        """var_decl -> tipo IDENT ('=' expr)? ';'"""
        type_tok = self.advance()
        name = self.expect_identifier("de variable")
        init = None
        if self.match("="):
            init = self.parse_expression()
        self.end_statement(f"la declaración de '{name.lexeme}'")
        return VarDecl(type_tok.lexeme, name.lexeme, init, name.line, name.column)

    def parse_assign(self) -> Assign:
        """asignacion -> IDENT '=' expr ';'"""
        name = self.advance()
        self.advance()  # '='
        value = self.parse_expression()
        self.end_statement(f"la asignación a '{name.lexeme}'")
        return Assign(name.lexeme, value, name.line, name.column)

    def parse_if(self) -> If:
        """si_stmt -> 'si' expr bloque ('sino' (si_stmt | bloque))?"""
        kw = self.advance()
        cond = self.parse_condition("si")
        then_block = self.parse_block("del 'si'")
        else_branch = None
        if self.match("sino"):
            else_branch = self.parse_if() if self.check("si") else self.parse_block("del 'sino'")
        return If(cond, then_block, else_branch, kw.line, kw.column)

    def parse_condition(self, kw: str) -> Expr:
        if self.check("{"):
            self.error(self.current, f"Falta la condición del '{kw}'")
        return self.parse_expression()

    def parse_while(self) -> While:
        """mientras_stmt -> 'mientras' expr bloque"""
        kw = self.advance()
        cond = self.parse_condition("mientras")
        return While(cond, self.parse_block("del 'mientras'"), kw.line, kw.column)

    def parse_repeat(self) -> Repeat:
        """repetir_stmt -> 'repetir' expr 'veces' bloque"""
        kw = self.advance()
        count = self.parse_expression()
        self.expect("veces", "después del número de repeticiones")
        return Repeat(count, self.parse_block("del 'repetir'"), kw.line, kw.column)

    def parse_for(self) -> For:
        """para_stmt -> 'para' IDENT 'desde' expr 'hasta' expr bloque"""
        kw = self.advance()
        var = self.expect_identifier("para la variable del ciclo 'para'")
        self.expect("desde", "en el ciclo 'para'")
        start = self.parse_expression()
        self.expect("hasta", "en el ciclo 'para'")
        end = self.parse_expression()
        return For(var.lexeme, start, end, self.parse_block("del 'para'"), kw.line, kw.column)

    def parse_return(self) -> Return:
        """retornar_stmt -> 'retornar' expr? ';'"""
        kw = self.advance()
        value = None if self.check(";") else self.parse_expression()
        self.end_statement("'retornar'")
        return Return(value, kw.line, kw.column)

    def parse_print(self) -> Print:
        """imprimir_stmt -> 'imprimir' '(' args? ')' ';'"""
        kw = self.advance()
        self.expect("(", "después de 'imprimir'")
        args = self.parse_args()
        self.expect(")", "para cerrar 'imprimir('")
        self.end_statement("'imprimir'")
        return Print(args, kw.line, kw.column)

    def parse_drone_command(self) -> DroneCommand:
        """comando_dron -> COMANDO DIRECCION? ( '(' args? ')' | args )? ';'"""
        cmd = self.advance()
        direction = None
        if self.current.category == TokenCategory.DIRECTION:
            direction = self.advance().lexeme
        args: List[Expr] = []
        if self.match("("):
            # ir_a(3, 4);  y  ir_a 3, 4;  son equivalentes
            args = self.parse_args()
            self.expect(")", f"para cerrar los argumentos de '{cmd.lexeme}'")
        elif not self.check(";") and not self.at_end():
            args = self.parse_args()
        self.end_statement(f"el comando '{cmd.lexeme}'")
        return DroneCommand(cmd.lexeme, direction, args, cmd.line, cmd.column)

    def parse_expr_stmt(self) -> ExprStmt:
        """expr_stmt -> expr ';'"""
        tok = self.current
        expr = self.parse_expression()
        self.end_statement("la expresión")
        return ExprStmt(expr, tok.line, tok.column)

    def parse_args(self) -> List[Expr]:
        """args -> expr (',' expr)*   (vacío si sigue ')')"""
        if self.check(")"):
            return []
        args = [self.parse_expression()]
        while self.match(","):
            args.append(self.parse_expression())
        return args

    # =========================== expresiones ==========================
    # Precedencia de menor a mayor: || , && , == != , < > <= >= , + - , * / % , unario

    def parse_expression(self) -> Expr:
        return self.parse_or()

    def _binary(self, next_level, operators) -> Expr:
        node = next_level()
        while self.current.type == TokenType.OPERATOR and self.current.lexeme in operators:
            op = self.advance()
            node = BinaryOp(node, op.lexeme, next_level(), op.line, op.column)
        return node

    def parse_or(self) -> Expr:
        return self._binary(self.parse_and, ("||",))

    def parse_and(self) -> Expr:
        return self._binary(self.parse_equality, ("&&",))

    def parse_equality(self) -> Expr:
        return self._binary(self.parse_comparison, ("==", "!="))

    def parse_comparison(self) -> Expr:
        return self._binary(self.parse_additive, (">", "<", ">=", "<="))

    def parse_additive(self) -> Expr:
        return self._binary(self.parse_multiplicative, ("+", "-"))

    def parse_multiplicative(self) -> Expr:
        return self._binary(self.parse_unary, ("*", "/", "%"))

    def parse_unary(self) -> Expr:
        """unario -> ('!' | '-') unario | primario"""
        if self.current.type == TokenType.OPERATOR and self.current.lexeme in ("!", "-"):
            op = self.advance()
            return UnaryOp(op.lexeme, self.parse_unary(), op.line, op.column)
        return self.parse_primary()

    def parse_primary(self) -> Expr:
        """primario -> ENTERO | DECIMAL | CADENA | verdadero | falso | SENSOR
                     | IDENT ( '(' args? ')' )? | '(' expr ')'"""
        tok = self.current
        if tok.type == TokenType.NUMBER:
            self.advance()
            return Literal(tok.literal_value, "entero", tok.line, tok.column)
        if tok.type == TokenType.FLOAT:
            self.advance()
            return Literal(tok.literal_value, "decimal", tok.line, tok.column)
        if tok.type == TokenType.STRING:
            self.advance()
            return Literal(tok.literal_value, "texto", tok.line, tok.column)
        if tok.lexeme in ("verdadero", "falso") and tok.type == TokenType.KEYWORD:
            self.advance()
            return Literal(tok.lexeme == "verdadero", "booleano", tok.line, tok.column)
        if tok.type == TokenType.KEYWORD and tok.lexeme in SENSORS:
            self.advance()
            return SensorRead(tok.lexeme, tok.line, tok.column)
        if tok.type == TokenType.IDENTIFIER:
            self.advance()
            if self.match("("):
                args = self.parse_args()
                self.expect(")", f"para cerrar la llamada a '{tok.lexeme}'")
                return Call(tok.lexeme, args, tok.line, tok.column)
            return Variable(tok.lexeme, tok.line, tok.column)
        if self.check("("):
            self.advance()
            expr = self.parse_expression()
            self.expect(")", f"para cerrar el paréntesis abierto en la línea {tok.line}, columna {tok.column}")
            return expr
        if tok.type == TokenType.KEYWORD:
            self.error(tok, f"Palabra clave '{tok.lexeme}' mal ubicada dentro de una expresión")
        self.error(tok, f"Se esperaba una expresión, se encontró {self.describe(tok)}")

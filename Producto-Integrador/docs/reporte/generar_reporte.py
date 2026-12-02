"""
generar_reporte.py - Genera docs/entregable_final.pdf (tamaño carta).

Todo el contenido técnico se obtiene del proyecto real para que el documento
no pueda contradecir al código:
  * las salidas de la demostración se obtienen ejecutando src/main.py;
  * los fragmentos de código se extraen de src/ por nombre de función/clase;
  * el AST de ejemplo se dibuja a partir del árbol que construye el parser;
  * las tablas de comandos y sensores se leen de src/drone.py.

Requisitos: Python 3.10+ y Google Chrome o Microsoft Edge (para imprimir el
HTML a PDF). Opcional: PyMuPDF (`pip install pymupdf`) para poner los números
de página en el índice.

Uso:  python docs/reporte/generar_reporte.py
"""

import ast as pyast
import html
import io
import re
import shutil
import subprocess
import sys
import textwrap
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.lexer import DroneLexer                       # noqa: E402
from src.tokens import TokenType, TokenCategory         # noqa: E402
from src.parser import DroneParser                      # noqa: E402
from src.semantic_analyzer import SemanticAnalyzer      # noqa: E402
from src.ast_nodes import _label, _children, Param      # noqa: E402
from src.drone import COMMANDS, SENSORS                 # noqa: E402
from src import utils                                   # noqa: E402

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser", "msedge",
]

TEAM = [
    ("Torres Alvineda Manuel de Jesús", "2223330201", "Parser, AST e integración", "MT"),
    ("Turrubiates Mejía Gilberto", "2223330202", "Análisis semántico y tabla de símbolos", "GT"),
    ("Vega Anguiano Alexa Fernanda", "2173330004", "Intérprete, simulador y pruebas", "AV"),
]
PROFESOR = "Muñoz Quintero Dante Adolfo"
FECHA = "Diciembre 2026"
REPO = "github.com/ManuelAlvi25/Programacion-de-sistemas-de-base-ll-Torres-Alvineda-Grupo-M/tree/main/Producto-Integrador"


# ================================ utilidades ================================

def esc(text: str) -> str:
    return html.escape(text, quote=False)


def run_cli(*args: str) -> str:
    """Ejecuta el compilador real y devuelve su salida estándar."""
    proc = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8")
    return proc.stdout.rstrip("\n")


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8").rstrip("\n")


def py_segment(rel: str, qualname: str, drop_docstring: bool = False) -> str:
    """Código fuente de una función/clase (p. ej. 'DroneParser.parse_if') de un archivo de src/."""
    source = read(rel)
    tree = pyast.parse(source)
    node = None
    scope = tree.body
    for part in qualname.split("."):
        node = next(n for n in scope if isinstance(n, (pyast.FunctionDef, pyast.ClassDef)) and n.name == part)
        scope = node.body
    lines = source.splitlines()
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])]) - 1
    body = lines[start:node.end_lineno]
    if drop_docstring and node.body and isinstance(node.body[0], pyast.Expr) and isinstance(
            getattr(node.body[0], "value", None), pyast.Constant) and isinstance(node.body[0].value.value, str):
        doc = node.body[0]
        body = lines[start:doc.lineno - 1] + lines[doc.end_lineno:node.end_lineno]
    return textwrap.dedent("\n".join(body))


def grammar_rules() -> str:
    g = read("grammar/DroneScript.g4")
    start = g.index("programa        :")
    end = g.index("// ----- vocabulario del dominio")
    return g[start:end].rstrip()


# ============================ resaltado de código ============================

def highlight_drs(code: str) -> str:
    """Resalta DroneScript usando el propio lexer del proyecto."""
    tokens, _ = DroneLexer(code).tokenize()
    starts = [0]
    for line in code.split("\n"):
        starts.append(starts[-1] + len(line) + 1)
    out, pos = [], 0
    types = {"entero", "decimal", "texto", "booleano", "vacio"}
    control = {"si", "sino", "mientras", "repetir", "veces", "para", "desde", "hasta",
               "funcion", "retornar", "imprimir", "verdadero", "falso"}
    for t in tokens:
        off = starts[t.line - 1] + t.column - 1
        gap = code[pos:off]
        out.append(re.sub(r"(//[^\n]*|/\*.*?\*/)", r'<span class="c">\1</span>', esc(gap), flags=re.S))
        lx = esc(code[off:off + len(t.lexeme)])
        if t.type == TokenType.STRING:
            cls = "s"
        elif t.type in (TokenType.NUMBER, TokenType.FLOAT):
            cls = "n"
        elif t.type == TokenType.KEYWORD and t.lexeme in types:
            cls = "t"
        elif t.type == TokenType.KEYWORD and t.lexeme in control:
            cls = "k"
        elif t.type == TokenType.KEYWORD:
            cls = "d"          # vocabulario del dron
        else:
            cls = ""
        out.append(f'<span class="{cls}">{lx}</span>' if cls else lx)
        pos = off + len(t.lexeme)
    out.append(re.sub(r"(//[^\n]*|/\*.*?\*/)", r'<span class="c">\1</span>', esc(code[pos:]), flags=re.S))
    return "".join(out)


PY_KW = {"def", "class", "return", "if", "elif", "else", "for", "while", "in", "not", "and", "or",
         "is", "None", "True", "False", "try", "except", "finally", "raise", "import", "from",
         "with", "as", "lambda", "pass", "break", "continue", "yield", "global"}


def highlight_py(code: str) -> str:
    """Resalta Python con el módulo tokenize; el texto entre tokens se copia tal cual."""
    starts = [0]
    for line in code.split("\n"):
        starts.append(starts[-1] + len(line) + 1)

    def offset(rc):
        return min(starts[rc[0] - 1] + rc[1], len(code))

    try:
        toks = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except (tokenize.TokenError, IndentationError):
        return esc(code)
    out, pos, prev_name = [], 0, ""
    for tok in toks:
        if tok.type in (tokenize.ENDMARKER, tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT):
            continue
        a, b = offset(tok.start), offset(tok.end)
        out.append(esc(code[pos:a]))
        pos = b
        s = esc(tok.string)
        if tok.type == tokenize.COMMENT:
            s = f'<span class="c">{s}</span>'
        elif tok.type == tokenize.STRING:
            s = f'<span class="s">{s}</span>'
        elif tok.type == tokenize.NUMBER:
            s = f'<span class="n">{s}</span>'
        elif tok.type == tokenize.NAME and tok.string in PY_KW:
            s = f'<span class="k">{s}</span>'
        elif tok.type == tokenize.NAME and prev_name in ("def", "class"):
            s = f'<span class="f">{s}</span>'
        elif tok.type == tokenize.OP and tok.string == "@":
            s = f'<span class="t">{s}</span>'
        if tok.type == tokenize.NAME:
            prev_name = tok.string
        out.append(s)
    out.append(esc(code[pos:]))
    return "".join(out).rstrip()


def code_block(code: str, lang: str, caption: str = "", file: str = "", cls: str = "") -> str:
    body = {"drs": highlight_drs, "py": highlight_py, "txt": esc}[lang](code)
    head = f'<div class="code-file">{esc(file)}</div>' if file else ""
    cap = f'<figcaption>{esc(caption)}</figcaption>' if caption else ""
    long = " long" if code.count(chr(10)) > 28 else ""   # los bloques largos sí pueden partirse
    return f'<figure class="code {lang} {cls}{long}">{head}<pre>{body}</pre>{cap}</figure>'


def terminal(cmd: str, output: str, caption: str = "") -> str:
    """Salida real del compilador, sin colores ni adornos: tal como se imprime."""
    cap = f'<figcaption>{esc(caption)}</figcaption>' if caption else ""
    long = " long" if output.count(chr(10)) > 18 else ""
    return (f'<figure class="term{long}"><div class="term-cmd">Comando: <code>{esc(cmd)}</code></div>'
            f'<pre>{esc(output)}</pre>{cap}</figure>')


def table(headers, rows, cls="") -> str:
    th = "".join(f"<th>{h}</th>" for h in headers)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>'


def callout(text: str, kind: str = "info") -> str:
    return f'<div class="callout {kind}">{text}</div>'


# ================================ diagramas ================================

def tree_svg(root, horizontal: bool, node_h=26, gap_leaf=10, gap_level=46, font=12, char_w=7.0,
             label_fn=None, children_fn=None, style_fn=None) -> str:
    """Dibuja un árbol genérico (vertical u horizontal) como SVG."""
    label_fn = label_fn or (lambda n: n[0])
    children_fn = children_fn or (lambda n: n[1])
    style_fn = style_fn or (lambda n: "")
    nodes = []

    def width_of(n):
        return max(40, len(label_fn(n)) * char_w + 18)

    def build(n, depth):
        kids = [build(c, depth + 1) for c in children_fn(n)]
        item = {"n": n, "depth": depth, "kids": kids, "w": width_of(n)}
        nodes.append(item)
        return item

    tree = build(root, 0)
    # posición a lo largo del eje de "hojas"
    # cada subárbol ocupa max(tamaño propio, suma de sus hijos): así un padre ancho no se encima
    def span(item):
        own = node_h if horizontal else item["w"]
        kids = sum(span(k) for k in item["kids"]) + gap_leaf * (len(item["kids"]) - 1)
        item["span"] = max(own, kids if item["kids"] else 0)
        return item["span"]

    def place(item, left):
        kids_span = sum(k["span"] for k in item["kids"]) + gap_leaf * (len(item["kids"]) - 1)
        start = left + (item["span"] - kids_span) / 2
        for k in item["kids"]:
            place(k, start)
            start += k["span"] + gap_leaf
        item["pos"] = left + item["span"] / 2

    span(tree)
    place(tree, 0.0)
    cursor = [tree["span"] + gap_leaf]
    max_depth = max(i["depth"] for i in nodes)
    if horizontal:
        col_w = [max((i["w"] for i in nodes if i["depth"] == d), default=0) for d in range(max_depth + 1)]
        col_x = [sum(col_w[:d]) + d * gap_level for d in range(max_depth + 1)]
        W, H = col_x[-1] + col_w[-1] + 4, cursor[0] - gap_leaf + 4
    else:
        W, H = cursor[0] - gap_leaf + 4, (max_depth + 1) * (node_h + gap_level) - gap_level + 4

    def box(item):
        if horizontal:
            x, y = col_x[item["depth"]] + 2, item["pos"] - node_h / 2 + 2
        else:
            x, y = item["pos"] - item["w"] / 2 + 2, item["depth"] * (node_h + gap_level) + 2
        return x, y

    parts = []
    for item in nodes:
        x, y = box(item)
        for k in item["kids"]:
            kx, ky = box(k)
            if horizontal:
                x1, y1, x2, y2 = x + item["w"], y + node_h / 2, kx, ky + node_h / 2
                mx = (x1 + x2) / 2
                parts.append(f'<path d="M{x1:.1f},{y1:.1f} C{mx:.1f},{y1:.1f} {mx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}" class="edge"/>')
            else:
                x1, y1, x2, y2 = x + item["w"] / 2, y + node_h, kx + k["w"] / 2, ky
                my = (y1 + y2) / 2
                parts.append(f'<path d="M{x1:.1f},{y1:.1f} C{x1:.1f},{my:.1f} {x2:.1f},{my:.1f} {x2:.1f},{y2:.1f}" class="edge"/>')
    for item in nodes:
        x, y = box(item)
        cls = style_fn(item["n"])
        parts.append(f'<g class="node {cls}"><rect x="{x:.1f}" y="{y:.1f}" width="{item["w"]:.1f}" height="{node_h}" rx="6"/>'
                     f'<text x="{x + item["w"] / 2:.1f}" y="{y + node_h / 2 + font * 0.36:.1f}">{esc(label_fn(item["n"]))}</text></g>')
    style = f"""<style>
      .edge{{fill:none;stroke:#b8aa98;stroke-width:1.3}}
      .node rect{{fill:#ffffff;stroke:#c9bba8;stroke-width:1.2}}
      .node text{{font:{font}px 'Cascadia Mono','Consolas',monospace;fill:#2b2f36;text-anchor:middle}}
      .node.root rect{{fill:#2b2f36;stroke:#2b2f36}} .node.root text{{fill:#fff;font-weight:600}}
      .node.decl rect{{fill:#fff1e6;stroke:#e8590c}}
      .node.stmt rect{{fill:#fef6dc;stroke:#d39b0a}}
      .node.expr rect{{fill:#eef3f7;stroke:#8aa1b4}}
      .node.lit rect{{fill:#f3f0ea;stroke:#c9bba8}}
      .node.drone rect{{fill:#e8590c;stroke:#e8590c}} .node.drone text{{fill:#fff}}
    </style>"""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}">'
            f'{style}{"".join(parts)}</svg>')


def grammar_svg() -> str:
    def n(label, *kids, cls=""):
        return (label, list(kids), cls)
    tree = n("programa", n("declaracion*",
        n("funcDecl", n("'funcion' tipoRetorno?", cls="lit"), n("IDENT '(' params? ')'", cls="lit"),
          n("bloque → '{' sentencia* '}'", cls="lit"), cls="decl"),
        n("sentencia",
          n("varDecl → tipo IDENT ('=' expr)? ';'", cls="lit"),
          n("asignacion → IDENT '=' expr ';'", cls="lit"),
          n("siStmt → 'si' expr bloque ('sino' …)?", cls="lit"),
          n("mientrasStmt → 'mientras' expr bloque", cls="lit"),
          n("repetirStmt → 'repetir' expr 'veces' bloque", cls="lit"),
          n("paraStmt → 'para' IDENT 'desde' expr 'hasta' expr bloque", cls="lit"),
          n("retornarStmt → 'retornar' expr? ';'", cls="lit"),
          n("imprimirStmt → 'imprimir' '(' args? ')' ';'", cls="lit"),
          n("comandoDron", n("comando", cls="drone"), n("direccion?", cls="drone"), n("args?", cls="lit"), cls="stmt"),
          n("exprStmt", n("expr → oLogico → … → unario → primario", cls="expr"), cls="stmt"),
          cls="stmt"), cls="decl"), cls="root")
    return tree_svg(tree, horizontal=True, node_h=24, gap_leaf=8, gap_level=34, font=11.5, char_w=6.7,
                    label_fn=lambda x: x[0], children_fn=lambda x: x[1], style_fn=lambda x: x[2])


def ast_svg(source: str) -> str:
    tokens, _ = DroneLexer(source).tokenize()
    program = DroneParser(tokens).parse()
    SemanticAnalyzer().analyze(program)

    def kids(node):
        return [c for _, c in _children(node) if not isinstance(c, Param)]

    def style(node):
        name = type(node).__name__
        if name == "Program":
            return "root"
        if name in ("FuncDecl", "Block"):
            return "decl"
        if name in ("If", "Return", "While", "Repeat", "For", "VarDecl", "Assign", "Print", "ExprStmt"):
            return "stmt"
        if name == "DroneCommand":
            return "drone"
        if name == "Literal":
            return "lit"
        return "expr"
    return tree_svg(program, horizontal=False, node_h=26, gap_leaf=12, gap_level=30, font=11.5, char_w=6.9,
                    label_fn=_label, children_fn=kids, style_fn=style)


def architecture_svg() -> str:
    boxes = [
        ("Archivo .drs", "código fuente", "src", None, "texto"),
        ("LEXER", "lexer.py", "phase", "2026-1", "→ List[Token]"),
        ("PARSER", "parser.py", "phase", "NUEVO", "→ AST"),
        ("SEMÁNTICO", "semantic_analyzer.py", "phase", "NUEVO", "→ AST anotado"),
        ("INTÉRPRETE", "interpreter.py", "phase", "NUEVO", "→ ejecución"),
        ("Salida", "programa + dron", "src", None, "texto + bitácora"),
    ]
    W, bw, gap, y0, bh = 960, 132, 33.6, 40, 92
    parts = ['<defs><marker id="ar" markerWidth="9" markerHeight="9" refX="7" refY="4.5" orient="auto">'
             '<path d="M0,0 L9,4.5 L0,9 z" fill="#2b2f36"/></marker></defs>']
    xs = [6 + i * (bw + gap) for i in range(len(boxes))]
    for i, (title, sub, kind, tag, produces) in enumerate(boxes):
        x = xs[i]
        fill, stroke, tc = ("#2b2f36", "#2b2f36", "#ffffff") if kind == "phase" else ("#fff7ef", "#e8590c", "#2b2f36")
        parts.append(f'<rect x="{x}" y="{y0}" width="{bw}" height="{bh}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<text x="{x + bw / 2}" y="{y0 + 34}" class="ar-t" fill="{tc}">{title}</text>')
        parts.append(f'<text x="{x + bw / 2}" y="{y0 + 54}" class="ar-s" fill="{"#f4c7a8" if kind == "phase" else "#7a5c45"}">{sub}</text>')
        parts.append(f'<text x="{x + bw / 2}" y="{y0 + 75}" class="ar-a" fill="{"#ffffff" if kind == "phase" else "#7a5c45"}">{produces}</text>')
        if tag:
            tw = 58 if tag == "NUEVO" else 54
            color = "#e8590c" if tag == "NUEVO" else "#7c8794"
            parts.append(f'<rect x="{x + bw / 2 - tw / 2}" y="{y0 - 11}" width="{tw}" height="20" rx="10" fill="{color}"/>')
            parts.append(f'<text x="{x + bw / 2}" y="{y0 + 3.5}" class="ar-tag">{tag}</text>')
    for i in range(len(boxes) - 1):
        x1, x2 = xs[i] + bw + 2, xs[i + 1] - 4
        y = y0 + bh / 2
        parts.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="#2b2f36" stroke-width="1.6" marker-end="url(#ar)"/>')
    # drone.py: usado por parser, semántico e intérprete
    dx1, dx2, dy = xs[2], xs[4] + bw, 186
    parts.append(f'<rect x="{dx1}" y="{dy}" width="{dx2 - dx1}" height="46" rx="10" fill="#fef6dc" stroke="#d39b0a" stroke-width="1.4"/>')
    parts.append(f'<text x="{(dx1 + dx2) / 2}" y="{dy + 20}" class="ar-t2">drone.py — comandos, sensores y firmas de tipos · DroneSimulator</text>')
    parts.append(f'<text x="{(dx1 + dx2) / 2}" y="{dy + 37}" class="ar-s2">el parser decide comando/sensor · el semántico valida argumentos · el intérprete ejecuta</text>')
    for i in (2, 3, 4):
        cx = xs[i] + bw / 2
        parts.append(f'<line x1="{cx}" y1="{y0 + bh}" x2="{cx}" y2="{dy}" stroke="#d39b0a" stroke-width="1.4" stroke-dasharray="4 3"/>')
    # ErrorReporter
    ex1, ex2, ey = xs[1], xs[4] + bw, 262
    parts.append(f'<rect x="{ex1}" y="{ey}" width="{ex2 - ex1}" height="50" rx="10" fill="#ffffff" stroke="#c0392b" stroke-width="1.4"/>')
    parts.append(f'<text x="{(ex1 + ex2) / 2}" y="{ey + 21}" class="ar-t2" fill="#c0392b">errors.py — ErrorReporter (manejo unificado de errores)</text>')
    parts.append(f'<text x="{(ex1 + ex2) / 2}" y="{ey + 39}" class="ar-s2 ar-mono">[FASE] Línea L, Columna C: mensaje   ·   LEXICO · SINTAXIS · SEMANTICO · EJECUCION</text>')
    for i in (1, 2, 3, 4):
        cx = xs[i] + bw / 2 + (18 if i > 1 else 0)
        y_start = y0 + bh if i == 1 else dy + 46
        parts.append(f'<line x1="{cx}" y1="{y_start}" x2="{cx}" y2="{ey}" stroke="#c0392b" stroke-width="1.2" stroke-dasharray="2 3"/>')
    style = """<style>
      svg text{font-family:'Segoe UI',Arial,sans-serif;text-anchor:middle}
      .ar-t{font-size:16px;font-weight:700;letter-spacing:.5px} .ar-s{font-size:10.5px;font-family:'Cascadia Mono',Consolas,monospace}
      .ar-a{font-size:11px;font-weight:600;font-family:'Cascadia Mono',Consolas,monospace}
      .ar-tag{font-size:10px;font-weight:700;fill:#fff;letter-spacing:.6px}
      .ar-t2{font-size:13px;font-weight:600;fill:#7a4b00} .ar-s2{font-size:11px;fill:#6b5a45} .ar-mono{font-family:'Cascadia Mono',Consolas,monospace;fill:#7a2a20}
    </style>"""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 322" width="{W}" height="322">{style}{"".join(parts)}</svg>'


DRONE_ICON = """<svg viewBox="0 0 220 220" xmlns="http://www.w3.org/2000/svg" class="drone-icon">
  <g fill="none" stroke="currentColor" stroke-width="7" stroke-linecap="round">
    <line x1="62" y1="62" x2="158" y2="158"/><line x1="158" y1="62" x2="62" y2="158"/>
    <circle cx="48" cy="48" r="30"/><circle cx="172" cy="48" r="30"/>
    <circle cx="48" cy="172" r="30"/><circle cx="172" cy="172" r="30"/>
  </g>
  <g fill="currentColor"><rect x="84" y="84" width="52" height="52" rx="14"/>
    <circle cx="48" cy="48" r="7"/><circle cx="172" cy="48" r="7"/><circle cx="48" cy="172" r="7"/><circle cx="172" cy="172" r="7"/></g>
  <circle cx="110" cy="110" r="9" fill="#e8590c"/>
</svg>"""


# ================================== estilos ==================================

CSS = r"""
@page { size: letter; margin: 1.8cm 1.7cm 1.7cm 1.7cm;
  @top-left { content: "DroneScript · Compilador Completo"; font: 600 8.5pt 'Segoe UI', sans-serif; color: #e8590c; }
  @top-right { content: "Programación de Sistemas de Base 2 · UAT · 2026-2"; font: 8.5pt 'Segoe UI', sans-serif; color: #7c8794; }
  @bottom-left { content: "Torres · Turrubiates · Vega"; font: 8.5pt 'Segoe UI', sans-serif; color: #7c8794; }
  @bottom-right { content: "Página " counter(page) " de " counter(pages); font: 600 8.5pt 'Segoe UI', sans-serif; color: #2b2f36; }
}
@page cover { margin: 0; @top-left { content: none } @top-right { content: none }
  @bottom-left { content: none } @bottom-right { content: none } }
:root { --ink:#2b2f36; --muted:#5f6875; --accent:#e8590c; --accent-soft:#fff1e6; --sand:#faf7f2;
        --line:#e7dfd4; --amber:#d39b0a; --ok:#2f855a; --err:#c0392b; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: 'Segoe UI', 'Calibri', Arial, sans-serif; font-size: 10.2pt; line-height: 1.5;
       color: var(--ink); margin: 0; background: #fff; }
p { margin: 0 0 9px; text-align: justify; }
strong { color: #1d2026; }
code, .mono { font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 9pt; }
p code, li code, td code { background: var(--sand); border: 1px solid var(--line); border-radius: 4px; padding: 0 4px; color: #8a3b0a; }

/* ----------------------------- portada ----------------------------- */
.cover { page: cover; height: 27.8cm; position: relative; overflow: hidden; background: #fff; }
.cover .band { background: var(--ink); color: #fff; padding: 1.6cm 2cm 1.3cm; position: relative; }
.cover .band::after { content: ""; position: absolute; left: 0; right: 0; bottom: -10px; height: 10px;
  background: repeating-linear-gradient(135deg, var(--accent) 0 18px, #f59f00 18px 36px); }
.cover .uni { font-size: 15pt; font-weight: 700; letter-spacing: 1.5px; }
.cover .fac { font-size: 10.5pt; color: #f4c7a8; margin-top: 4px; }
.cover .drone-icon { position: absolute; right: 1.6cm; top: 1.1cm; width: 3.6cm; color: #ffffff; opacity: .95; }
.cover .main { padding: 2.2cm 2cm 0; }
.cover .kicker { font-size: 10pt; font-weight: 700; letter-spacing: 3px; color: var(--accent); text-transform: uppercase; }
.cover h1 { font-size: 50pt; line-height: 1; margin: 10px 0 6px; letter-spacing: -1.5px; color: var(--ink); }
.cover .subtitle { font-size: 17pt; color: var(--muted); font-weight: 300; margin-bottom: 4px; }
.cover .project { font-size: 11pt; color: var(--ink); margin-top: 14px; padding-left: 12px; border-left: 4px solid var(--accent); }
.cover .meta { display: grid; grid-template-columns: 1fr 1fr; gap: 0; margin: 1.1cm 0 0; border-top: 1px solid var(--line); }
.cover .meta div { padding: 9px 0; border-bottom: 1px solid var(--line); font-size: 10pt; }
.cover .meta div:nth-child(odd) { padding-right: 18px; }
.cover .meta b { display: block; font-size: 7.5pt; letter-spacing: 1.5px; text-transform: uppercase; color: var(--accent); }
.cover .team-title { margin: 1cm 0 10px; font-size: 8pt; letter-spacing: 2.5px; font-weight: 700; color: var(--muted); text-transform: uppercase; }
.cover .team { display: grid; grid-template-columns: 1fr; gap: 10px; }
.cover .member { display: flex; align-items: center; gap: 14px; background: var(--sand); border-radius: 10px; padding: 10px 14px; }
.cover .avatar { width: 40px; height: 40px; border-radius: 10px; background: var(--ink); color: #fff; font-weight: 700;
  display: flex; align-items: center; justify-content: center; font-size: 11pt; }
.cover .member:nth-child(2) .avatar { background: var(--accent); }
.cover .member:nth-child(3) .avatar { background: var(--amber); }
.cover .member .name { font-weight: 600; font-size: 11pt; }
.cover .member .role { font-size: 9pt; color: var(--muted); }
.cover .member .id { margin-left: auto; font-family: 'Cascadia Mono', Consolas, monospace; font-size: 9pt; color: var(--muted); }
.cover .foot { position: absolute; bottom: 1.2cm; left: 2cm; right: 2cm; display: flex; justify-content: space-between;
  font-size: 8.5pt; color: var(--muted); border-top: 1px solid var(--line); padding-top: 8px; }

/* ----------------------------- índice ----------------------------- */
.toc h2 { margin-top: 0; }
.toc ol { list-style: none; padding: 0; margin: 0; }
.toc li { display: flex; align-items: baseline; gap: 8px; padding: 5px 0; }
.toc li.l1 { font-weight: 600; font-size: 11.5pt; margin-top: 8px; border-top: 1px solid var(--line); padding-top: 10px; }
.toc li.l2 { padding-left: 34px; color: var(--muted); font-size: 10pt; }
.toc .num { color: var(--accent); font-weight: 700; min-width: 26px; }
.toc .dots { flex: 1; border-bottom: 1px dotted #c9bba8; transform: translateY(-4px); }
.toc .pg { font-family: 'Cascadia Mono', Consolas, monospace; font-size: 9.5pt; color: var(--ink); }

/* ----------------------------- títulos ----------------------------- */
section.chapter { break-before: auto; }
section.toc, section.toc + section.chapter { break-before: page; }
section.chapter > h2:first-child { margin-top: 24px; }
section.toc > h2:first-child, section.toc + section.chapter > h2:first-child { margin-top: 0; }
h2 { font-size: 21pt; margin: 0 0 16px; display: flex; align-items: center; gap: 14px; color: var(--ink); letter-spacing: -.3px; }
h2 .n { display: inline-flex; align-items: center; justify-content: center; min-width: 46px; height: 46px; border-radius: 12px;
        background: var(--accent); color: #fff; font-size: 17pt; }
h3 { font-size: 13.5pt; margin: 20px 0 8px; color: var(--ink); padding-bottom: 4px; border-bottom: 2px solid var(--accent-soft); }
h3 .n { color: var(--accent); margin-right: 6px; }
h4 { font-size: 11pt; margin: 14px 0 6px; color: #7a4b00; }
h2, h3, h4 { break-after: avoid; break-inside: avoid; }
figure.code:not(.long), figure.term:not(.long), .diagram { break-inside: avoid; }
figure.code.grammar pre { column-count: 2; column-gap: 22px; column-rule: 1px solid #e7dfd4; font-size: 7.6pt; }

ul.list { margin: 4px 0 10px; padding-left: 0; list-style: none; }
ul.list li { position: relative; padding-left: 20px; margin: 4px 0; }
ul.list li::before { content: ""; position: absolute; left: 4px; top: .62em; width: 7px; height: 7px; border-radius: 2px; background: var(--accent); }
ol.goals { counter-reset: g; list-style: none; padding: 0; margin: 6px 0; }
ol.goals li { counter-increment: g; position: relative; padding: 8px 10px 8px 46px; margin: 6px 0; background: var(--sand); border-radius: 8px; }
ol.goals li::before { content: counter(g); position: absolute; left: 10px; top: 7px; width: 26px; height: 26px; border-radius: 7px;
  background: var(--ink); color: #fff; font-weight: 700; display: flex; align-items: center; justify-content: center; font-size: 10pt; }

/* ----------------------------- tablas ----------------------------- */
table { width: 100%; border-collapse: collapse; margin: 8px 0 14px; font-size: 9.6pt; break-inside: auto; }
thead th { background: var(--ink); color: #fff; text-align: left; padding: 7px 9px; font-weight: 600; font-size: 9pt; }
thead th:first-child { border-top-left-radius: 6px; } thead th:last-child { border-top-right-radius: 6px; }
tbody td { padding: 6px 9px; border-bottom: 1px solid var(--line); vertical-align: top; }
tbody tr:nth-child(even) td { background: #fcfaf7; }
tr { break-inside: avoid; }
table.compact { font-size: 8.8pt; } table.compact td { padding: 4px 8px; }
.ok { color: var(--ok); font-weight: 700; } .err { color: var(--err); font-weight: 700; }

/* ------------------------------ código ------------------------------ */
figure { margin: 10px 0 14px; }
figcaption { font-size: 8.6pt; color: var(--muted); margin-top: 5px; text-align: center; font-style: italic; }
figure.code { background: var(--sand); border: 1px solid var(--line); border-left: 4px solid var(--accent); border-radius: 6px; }
figure.code .code-file { font: 600 8pt 'Cascadia Mono', Consolas, monospace; color: #8a3b0a; padding: 6px 12px 0; }
figure.code pre, figure.term pre { margin: 0; padding: 9px 12px 10px; font-family: 'Cascadia Mono', 'Consolas', monospace;
  font-size: 7.9pt; line-height: 1.42; white-space: pre-wrap; word-break: break-word; }
figure.code figcaption { background: #fff; margin: 0; padding: 5px 0 0; }
figure.code.py pre { font-size: 7.7pt; }
.code .k { color: #b3400a; font-weight: 600; } .code .t { color: #7b3fb3; font-weight: 600; } .code .d { color: #0b6e99; font-weight: 600; }
.code .s { color: #2f7d32; } .code .n { color: #9a5b00; } .code .c { color: #8c8577; font-style: italic; } .code .f { color: #0b6e99; font-weight: 600; }
figure.term { border: 1px solid #c9c9c9; border-radius: 4px; background: #ffffff; color: #000000; }
figure.term .term-cmd { font-size: 8.6pt; color: var(--muted); padding: 5px 12px 0; }
figure.term .term-cmd code { background: none; border: none; padding: 0; color: #000000; }
figure.term figcaption { margin: 0; padding: 5px 0 6px; border-top: 1px solid #e5e5e5; }

/* ----------------------------- callouts ----------------------------- */
.callout { border-radius: 8px; padding: 10px 14px; margin: 10px 0 14px; font-size: 10pt; break-inside: avoid; }
.callout.info { background: var(--accent-soft); border-left: 4px solid var(--accent); }
.callout.note { background: #fef6dc; border-left: 4px solid var(--amber); }
.callout.ok { background: #eaf6ef; border-left: 4px solid var(--ok); }
.diagram { text-align: center; margin: 10px 0 4px; break-inside: avoid; }
.diagram svg { max-width: 100%; height: auto; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.checks { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 14px; margin: 8px 0 12px; }
.checks div { background: #eaf6ef; border-radius: 6px; padding: 6px 10px; font-size: 9.6pt; }
.checks div::before { content: "✔ "; color: var(--ok); font-weight: 700; }
.member-c { display: grid; grid-template-columns: 46px 1fr; gap: 12px; margin: 12px 0; break-inside: avoid; }
.member-c .avatar { width: 46px; height: 46px; border-radius: 12px; background: var(--ink); color: #fff; font-weight: 700;
  display: flex; align-items: center; justify-content: center; }
.member-c:nth-of-type(2) .avatar { background: var(--accent); } .member-c:nth-of-type(3) .avatar { background: var(--amber); }
.member-c .who { font-weight: 700; } .member-c .role { font-size: 9pt; color: var(--muted); margin-bottom: 4px; }
.refs p { padding-left: 34px; text-indent: -34px; text-align: left; }
.endnote { margin-top: 1.4cm; text-align: center; color: var(--muted); font-size: 9pt; border-top: 1px solid var(--line); padding-top: 10px; }
.avoid { break-inside: avoid; }
"""


# ================================= contenido =================================

def build_html(page_numbers: dict) -> str:
    tok_counts = {}
    for cat in utils.KEYWORDS_MAP.values():
        tok_counts[cat] = tok_counts.get(cat, 0) + 1
    n_keywords = len(utils.KEYWORDS_MAP)

    # ---------- salidas reales del compilador ----------
    out_mision = run_cli("src/main.py", "tests/valid/mision_completa.drs")
    out_factorial_ast = run_cli("src/main.py", "tests/valid/factorial.drs", "--ast", "--quiet")
    out_syntax = run_cli("src/main.py", "tests/invalid/syntax_errors.drs")
    out_semantic = run_cli("src/main.py", "tests/invalid/semantic_errors.drs", "--quiet")
    out_undef = run_cli("src/main.py", "tests/invalid/undefined_variables.drs", "--quiet")
    out_types = run_cli("src/main.py", "tests/invalid/type_errors.drs", "--quiet")
    out_runtime = run_cli("src/main.py", "tests/invalid/runtime_errors.drs")
    out_drone = run_cli("src/main.py", "tests/invalid/drone_errors.drs", "--quiet")
    out_recursion = run_cli("src/main.py", "tests/invalid/recursion_errors.drs", "--quiet")
    out_lex = run_cli("src/main.py", "tests/invalid/mixed_errors.drs", "--quiet")
    out_funciones = run_cli("src/main.py", "tests/valid/funciones.drs", "--quiet")
    out_primos = run_cli("src/main.py", "examples/primos.drs", "--quiet")
    out_cuadricula = run_cli("src/main.py", "examples/busqueda_cuadricula.drs", "--quiet")
    out_tokens = run_cli("src/main.py", "examples/hola_dron.drs", "--tokens", "--check")
    out_tests = run_cli("tests/test_runner.py")
    passed = re.search(r"Resultado: (\d+)/(\d+)", out_tests)
    n_pass, n_total = (passed.group(1), passed.group(2)) if passed else ("?", "?")

    def strip_header(text):  # quita la línea "DroneScript · compilando ..."
        return "\n".join(l for l in text.split("\n") if not l.startswith("DroneScript · compilando"))

    pg = lambda key: page_numbers.get(key, "")   # noqa: E731

    toc_items = [
        ("l1", "1", "Introducción", "s1"), ("l1", "2", "Objetivos", "s2"),
        ("l1", "3", "Especificación del Lenguaje", "s3"),
        ("l2", "3.1", "Categorías de token", "s3_1"), ("l2", "3.2", "Tipos de datos y operadores", "s3_2"),
        ("l2", "3.3", "Gramática EBNF", "s3_3"), ("l2", "3.4", "Construcciones del lenguaje", "s3_4"),
        ("l2", "3.5", "Comandos y sensores del dron", "s3_5"),
        ("l1", "4", "Arquitectura del Compilador", "s4"),
        ("l1", "5", "Implementación", "s5"),
        ("l2", "5.1", "Parser y construcción del AST", "s5_1"),
        ("l2", "5.2", "Análisis semántico y tabla de símbolos", "s5_2"),
        ("l2", "5.3", "Intérprete", "s5_3"), ("l2", "5.4", "Manejo unificado de errores", "s5_4"),
        ("l1", "6", "Demostración Funcional", "s6"),
        ("l2", "6.1", "Ejecución con programa válido complejo", "s6_1"),
        ("l2", "6.2", "Errores sintácticos detectados", "s6_2"),
        ("l2", "6.3", "Errores semánticos", "s6_3"), ("l2", "6.4", "Errores de tipo", "s6_4"),
        ("l2", "6.5", "Errores en tiempo de ejecución", "s6_5"),
        ("l2", "6.6", "Salida generada y suite de pruebas", "s6_6"),
        ("l1", "7", "Conclusiones", "s7"), ("l1", "8", "Referencias", "s8"),
    ]
    toc = "".join(f'<li class="{lvl}"><span class="num">{num}</span><span>{title}</span>'
                  f'<span class="dots"></span><span class="pg">{pg(key)}</span></li>'
                  for lvl, num, title, key in toc_items)

    def marker(key):  # texto invisible que permite localizar la página de cada sección
        return f'<span style="font-size:1px;color:#fff">@@{key}@@</span>'

    team_cards = "".join(
        f'<div class="member"><div class="avatar">{ini}</div><div><div class="name">{esc(name)}</div>'
        f'<div class="role">{esc(role)}</div></div><div class="id">{mat}</div></div>'
        for name, mat, role, ini in TEAM)

    cat_rows = [
        ("KEYWORD (dominio)", "despegar, mover, norte, gps, lidar, tomar_foto, bateria…",
         f"{n_keywords - 4 - tok_counts.get(TokenCategory.DATA_TYPE, 0) - tok_counts.get(TokenCategory.CONDITIONAL, 0)} palabras de 12 categorías del dron"),
        ("KEYWORD (control)", "si, sino, mientras, repetir, veces, para, desde, hasta",
         f"{tok_counts.get(TokenCategory.CONDITIONAL, 0)} palabras de control de flujo"),
        ("KEYWORD (tipos)", "entero, decimal, texto, booleano, verdadero, falso",
         f"{tok_counts.get(TokenCategory.DATA_TYPE, 0)} palabras de tipos y literales lógicos"),
        ("KEYWORD (funciones)", "funcion, retornar, imprimir, vacio", "4 palabras nuevas en la fase 2"),
        ("IDENTIFIER", "x, distancia_total, _sensor1", "Nombres de variables, parámetros y funciones"),
        ("NUMBER", "0, 42, 1024", "Literales enteros"),
        ("FLOAT", "3.14, 0.5, 20.0", "Literales decimales"),
        ("STRING", '"hola", "zona\\tA"', "Cadenas con escapes \\n \\t \\\" \\\\"),
        ("OPERATOR", "+ - * / %  < > <= >= == !=  && || !  =", "Aritméticos, comparación, lógicos y asignación"),
        ("DELIMITER", "( ) { } [ ] ; , :", "Agrupación, bloques y separadores"),
    ]
    cat_rows = [(f"<code>{a}</code>", esc(b), esc(c)) for a, b, c in cat_rows]

    prec_rows = [
        ("1 (menor)", "<code>||</code>", "O lógico", "booleano"), ("2", "<code>&amp;&amp;</code>", "Y lógico", "booleano"),
        ("3", "<code>==  !=</code>", "Igualdad", "booleano"), ("4", "<code>&lt;  &gt;  &lt;=  &gt;=</code>", "Comparación", "booleano"),
        ("5", "<code>+  -</code>", "Suma, resta, concatenación de texto", "numérico / texto"),
        ("6", "<code>*  /  %</code>", "Producto, división, módulo", "numérico"),
        ("7 (mayor)", "<code>!  -</code> (unarios)", "Negación lógica y aritmética", "booleano / numérico"),
    ]
    type_rows = [
        ("<code>entero</code>", "<code>42</code>, <code>-7</code>", "Entero con signo. <code>entero / entero</code> trunca hacia cero."),
        ("<code>decimal</code>", "<code>3.5</code>, <code>20.0</code>", "Punto flotante. Acepta enteros (promoción implícita)."),
        ("<code>texto</code>", '<code>"zona A"</code>', "Cadena. <code>+</code> concatena dos textos."),
        ("<code>booleano</code>", "<code>verdadero</code>, <code>falso</code>", "Resultado de comparaciones; requerido en condiciones."),
        ("<code>vacio</code>", "—", "Solo como tipo de retorno: la función no produce valor."),
    ]

    main_cmds = ["despegar", "aterrizar", "mover", "avanzar", "retroceder", "subir", "bajar", "rotar",
                 "ir_a", "orbitar", "tomar_foto", "regresar_base", "transmitir", "cargar"]

    def firma(name):
        spec = COMMANDS[name]
        parts = (["dirección"] if spec.needs_direction else []) + [
            p if i < spec.min_args else f"[{p}]" for i, p in enumerate(spec.params)]
        return ", ".join(parts) or "—"
    cmd_rows = [(f"<code>{c}</code>", esc(firma(c)), esc(COMMANDS[c].description or "—")) for c in main_cmds]
    other_cmds = ", ".join(f"<code>{c}</code>" for c in COMMANDS if c not in main_cmds)
    sensor_rows = [(f"<code>{s}</code>", f"<code>{t}</code>") for s, t in SENSORS.items()]
    half = (len(sensor_rows) + 1) // 2

    validations = [
        ("Variable no declarada", "<code>entero x = y + 5;</code>", "Variable 'y' no declarada"),
        ("Redeclaración en el mismo alcance", "<code>entero x = 2;</code> (x ya existe)", "La variable 'x' ya fue declarada en este alcance"),
        ("Uso fuera de alcance", "<code>imprimir(i);</code> tras el <code>para</code>", "Variable 'i' no declarada"),
        ("Función inexistente", "<code>dividir(4, 2)</code>", "Función 'dividir' no declarada"),
        ("Número de argumentos", "<code>multiplicar(10)</code>", "espera 2 argumento(s), se recibieron 1"),
        ("Tipo de argumento", "<code>area(falso)</code>", "El argumento 'lado' de 'area' debe ser decimal"),
        ("Asignación a función", "<code>multiplicar = 3;</code>", "No se puede asignar un valor a la función"),
        ("Asignación a sensor", "<code>nivel_bateria = 100;</code>", "es de solo lectura"),
        ("Operación entre tipos", '<code>"Halcon" + 5</code>', "no se puede sumar texto y entero"),
        ("Tipo de retorno", '<code>retornar "alta";</code> en función entero', "Tipo de retorno incorrecto"),
        ("Retorno en todos los caminos", "<code>si</code> sin <code>sino</code>", "debe retornar decimal en todos los caminos"),
        ("Condición no booleana", "<code>si nivel_bateria { … }</code>", "La condición de 'si' debe ser booleano"),
        ("Retornar fuera de función", "<code>retornar 1;</code> global", "solo puede usarse dentro de una función"),
        ("Función vacio en expresión", "<code>entero s = saludar();</code>", "no retorna un valor"),
        ("Comandos del dron", "<code>mover 10;</code> · <code>avanzar \"diez\";</code>", "necesita una dirección · debe ser decimal"),
    ]
    validations = [(a, b, f'<span class="err">✖</span> {esc(c)}') for a, b, c in validations]

    ast_example = 'funcion entero doble(entero n) {\n    retornar n * 2;\n}\nsi doble(3) > 5 {\n    mover norte doble(3);\n}'

    # ------------------------------------------------------------------
    # fragmentos precalculados (Python 3.11 no admite barras invertidas en expresiones de f-string)
    _snip0 = code_block('funcion decimal area_rectangulo(decimal base, decimal alto) {\n    retornar base * alto;\n}\n\ndecimal a = area_rectangulo(4, 2.5);   // el entero 4 se promueve a decimal\nimprimir("area:", a);', "drs", "Programa válido: declaración y uso de una función tipada")
    _snip1 = code_block('entero nivel = 100;\nmientras nivel >= 0 {\n    si nivel >= 50 {\n        imprimir(nivel, "% -> normal");\n    } sino si nivel >= 20 {\n        imprimir(nivel, "% -> baja");\n    } sino {\n        regresar_base;\n    }\n    nivel = nivel - 15;\n}', "drs", "Control de flujo: mientras + si / sino si / sino anidados")
    _snip2 = code_block('despegar 15;\nrepetir 4 veces {    // cuadrado de 20 m\n    avanzar 20;\n    rotar 90;\n}\npara i desde 1 hasta 3 {\n    ir_a(i * 5, 0);\n    tomar_foto("punto");\n}\nmientras !detectar_obstaculo {\n    mover norte 2;\n}\nregresar_base;', "drs", "repetir, para y mientras combinados con comandos y sensores")
    _snip3 = code_block(py_segment("src/parser.py", "DroneParser._binary") + "\n\n" + py_segment("src/parser.py", "DroneParser.parse_if"), "py", "Precedencia por niveles y la producción del si / sino si / sino", "src/parser.py")
    _snip4 = code_block(py_segment("src/ast_nodes.py", "Expr") + "\n\n" + py_segment("src/ast_nodes.py", "FuncDecl") + "\n\n" + py_segment("src/ast_nodes.py", "DroneCommand", drop_docstring=True) + "\n\n" + py_segment("src/ast_nodes.py", "BinaryOp"), "py", "Algunos nodos del AST (20 clases en total)", "src/ast_nodes.py")
    _snip5 = code_block(py_segment("src/symbol_table.py", "Symbol", drop_docstring=True).split("    def describe")[0].rstrip() + "\n\n" + py_segment("src/symbol_table.py", "SymbolTable.enter_scope") + "\n\n" + py_segment("src/symbol_table.py", "SymbolTable.declare") + "\n\n" + py_segment("src/symbol_table.py", "SymbolTable.lookup"), "py", "Tabla de símbolos con una pila de alcances", "src/symbol_table.py")
    _snip6 = code_block(py_segment("src/errors.py", "CompilerError", drop_docstring=True) + "\n\n" + py_segment("src/errors.py", "ErrorReporter.report") + "\n\n" + py_segment("src/errors.py", "ErrorReporter.format"), "py", "Sistema unificado de reporte de errores para todas las fases", "src/errors.py")

    body = f"""
<section class="cover">
  <div class="band">
    <div class="uni">UNIVERSIDAD AUTÓNOMA DE TAMAULIPAS</div>
    <div class="fac">Facultad de Ingeniería Tampico · Programación de Sistemas de Base 2</div>
    {DRONE_ICON}
  </div>
  <div class="main">
    <div class="kicker">Proyecto Integrador Semestral</div>
    <h1>DroneScript</h1>
    <div class="subtitle">Compilador Completo: Parser, Análisis Semántico e Intérprete</div>
    <div class="project">Continuación del analizador léxico (2026-1): pipeline completo
      <b>Lexer → Parser → Semántico → Intérprete</b> para un lenguaje de control de drones.</div>
    <div class="meta">
      <div><b>Semestre</b>2026-2</div><div><b>Materia</b>Programación de Sistemas de Base 2</div>
      <div><b>Institución</b>Universidad Autónoma de Tamaulipas</div><div><b>Fecha</b>{FECHA}</div>
      <div><b>Profesor</b>{PROFESOR}</div><div><b>Repositorio</b><span class="mono" style="font-size:7.4pt;word-break:break-all">{REPO}</span></div>
    </div>
    <div class="team-title">Integrantes del equipo</div>
    <div class="team">{team_cards}</div>
  </div>
  <div class="foot"><span>Entregable final · Demostración funcional</span><span>Torres · Turrubiates · Vega</span></div>
</section>

<section class="chapter toc">
  <h2><span class="n">≡</span>Tabla de Contenido</h2>
  <ol>{toc}</ol>
</section>

<section class="chapter">
  <h2>{marker("s1")}<span class="n">1</span>Introducción</h2>
  <p>En el semestre 2026-1 el equipo construyó <strong>DroneScript Lexer</strong>, un analizador léxico escrito desde cero en
  Python para un lenguaje orientado al control de drones, con {n_keywords - 4} palabras reservadas organizadas en 14 categorías
  semánticas, manejo de errores con línea y columna y salidas en tabla, JSON y texto simple.</p>
  <p>Este semestre completamos el compilador agregando las fases restantes, de modo que un programa <code>.drs</code> ya no
  solo se convierte en tokens: se valida su estructura, se comprueba su significado y se <strong>ejecuta</strong>.
  El resultado observable de un programa DroneScript es la misión de vuelo, que se ejecuta sobre un dron simulado
  (posición, altura, rumbo y batería).</p>
  <ul class="list">
    <li><strong>Parser descendente recursivo LL(1)</strong>: valida la gramática EBNF de DroneScript y construye un
    Árbol de Sintaxis Abstracta (AST). Detecta errores con línea y columna y se recupera en modo pánico.</li>
    <li><strong>Análisis semántico</strong>: tabla de símbolos con alcances global, de función y de bloque; verificación de
    tipos estáticos (<code>entero</code>, <code>decimal</code>, <code>texto</code>, <code>booleano</code>), de llamadas a
    funciones y de los comandos del dron. Produce un AST anotado con tipos.</li>
    <li><strong>Intérprete directo</strong>: recorre el AST anotado (patrón Visitor), con funciones, recursión, variables
    locales y globales, y un simulador de dron determinista.</li>
    <li><strong>Manejo unificado de errores</strong>: las cuatro fases reportan con el mismo formato
    <code>[FASE] Línea L, Columna C: mensaje</code> y señalan la posición en el código.</li>
  </ul>
  {callout("<strong>Resultado:</strong> un compilador educativo completo capaz de analizar, validar y ejecutar programas "
           "DroneScript reales, integrado en un pipeline estable, sin dependencias externas y verificado con una suite de "
           f"<strong>{n_total} pruebas automáticas ({n_pass}/{n_total} aprobadas)</strong>.", "info")}
  <h3>Dominio del lenguaje</h3>
  <p>DroneScript abstrae las operaciones de un dron en un vocabulario en español: control de vuelo (<code>despegar</code>,
  <code>aterrizar</code>), movimiento (<code>mover norte 10</code>, <code>rotar 90</code>), navegación (<code>ir_a(x, y)</code>),
  cámara (<code>tomar_foto</code>) y lectura de sensores (<code>nivel_bateria</code>, <code>sensor_distancia</code>,
  <code>detectar_obstaculo</code>). En la fase 2 estos elementos dejaron de ser solo tokens y se convirtieron en
  <strong>sentencias y expresiones con tipo</strong>, validadas por el analizador semántico y ejecutadas por el intérprete.</p>

  <h2 style="margin-top:28px">{marker("s2")}<span class="n">2</span>Objetivos</h2>
  <h3>Objetivo General</h3>
  <p>Completar el traductor DroneScript implementando un analizador sintáctico, un análisis semántico y un intérprete,
  integrando las fases anteriores en un pipeline unificado y funcional que analice, valide y ejecute programas escritos
  en DroneScript.</p>
  <h3>Objetivos Específicos</h3>
  <ol class="goals">
    <li>Implementar un parser descendente recursivo (LL(1)) que valide la gramática EBNF de DroneScript.</li>
    <li>Construir un AST con nodos para declaraciones, sentencias, expresiones y comandos del dron.</li>
    <li>Implementar una tabla de símbolos con análisis de alcance (global, función y bloque).</li>
    <li>Validar tipos (<code>entero</code>, <code>decimal</code>, <code>texto</code>, <code>booleano</code>), llamadas a
    funciones (parámetros y tipo de retorno) e identificadores no declarados.</li>
    <li>Ejecutar programas DroneScript mediante un intérprete directo del AST con un dron simulado.</li>
    <li>Detectar y reportar errores con ubicación precisa (línea y columna) en todas las fases del pipeline.</li>
    <li>Probar con 5+ programas válidos y 4+ programas con errores intencionados en cada fase.</li>
  </ol>
</section>

<section class="chapter">
  <h2>{marker("s3")}<span class="n">3</span>Especificación del Lenguaje</h2>
  <h3>{marker("s3_1")}<span class="n">3.1</span>Categorías de Token</h3>
  <p>El lexer del semestre anterior se conserva. Solo se agregaron las palabras reservadas de funciones
  (<code>funcion</code>, <code>retornar</code>, <code>imprimir</code>, <code>vacio</code>) para un total de
  <strong>{n_keywords} palabras reservadas</strong>, y se corrigieron dos defectos encontrados al integrarlo con el parser:
  los operadores <code>&amp;&amp;</code> y <code>||</code> no se reconocían y las secuencias de escape perdían la barra invertida.</p>
  {table(["Categoría", "Ejemplos", "Descripción"], cat_rows)}
  <p>Los comentarios <code>// …</code> y <code>/* … */</code> y los espacios en blanco se descartan en el análisis léxico.</p>

  <h3>{marker("s3_2")}<span class="n">3.2</span>Tipos de Datos y Operadores</h3>
  <p>DroneScript tiene tipado <strong>estático y explícito</strong>: toda variable se declara con su tipo y el analizador
  semántico conoce el tipo de cada expresión antes de ejecutar el programa.</p>
  {table(["Tipo", "Literales", "Reglas"], type_rows)}
  <h4>Precedencia de operadores</h4>
  {table(["Nivel", "Operadores", "Significado", "Resultado"], prec_rows, "compact")}
  <p>Todos los operadores binarios son asociativos a la izquierda; <code>&amp;&amp;</code> y <code>||</code> se evalúan en
  cortocircuito.</p>

  <h3>{marker("s3_3")}<span class="n">3.3</span>Gramática EBNF</h3>
  <p>Gramática sintáctica completa, tomada de <code>grammar/DroneScript.g4</code>. Cada regla corresponde a un método
  <code>parse_*</code> del parser.</p>
  {code_block(grammar_rules(), "txt", "Reglas sintácticas de DroneScript (notación ANTLR/EBNF)", "grammar/DroneScript.g4")}
  <div class="diagram">{grammar_svg()}</div>
  <figcaption>Árbol de producciones: de <code>programa</code> a cada tipo de sentencia (docs/grammar_diagram.png)</figcaption>
</section>

<section class="chapter">
  <h3 style="margin-top:0">{marker("s3_4")}<span class="n">3.4</span>Construcciones del Lenguaje</h3>
  <h4>Declaración de función con parámetros, retorno y llamada</h4>
  {_snip0}
  <div class="two">
    <div><h4>Estructuras de control anidadas</h4>{_snip1}</div>
    <div><h4>Ciclos, comandos y sensores</h4>{_snip2}</div>
  </div>

  <h3>{marker("s3_5")}<span class="n">3.5</span>Comandos y Sensores del Dron</h3>
  <p>Los <strong>comandos</strong> son sentencias; su firma (dirección y argumentos) se define en <code>src/drone.py</code>
  y la valida el analizador semántico. Los argumentos entre corchetes son opcionales. Los argumentos pueden escribirse con
  o sin paréntesis: <code>ir_a(3, 4);</code> equivale a <code>ir_a 3, 4;</code>.</p>
  {table(["Comando", "Argumentos", "Efecto en el dron simulado"], cmd_rows, "compact")}
  <p style="font-size:9.4pt">Comandos sin argumentos que solo se registran en la bitácora: {other_cmds}.</p>
  <p>Los <strong>sensores</strong> son expresiones de solo lectura con tipo fijo. Asignarles un valor es un error semántico.</p>
  <div class="two">
    {table(["Sensor", "Tipo"], sensor_rows[:half], "compact")}
    {table(["Sensor", "Tipo"], sensor_rows[half:], "compact")}
  </div>
</section>

<section class="chapter">
  <h2>{marker("s4")}<span class="n">4</span>Arquitectura del Compilador</h2>
  <p>El compilador está organizado como un <strong>pipeline</strong> de cuatro fases secuenciales. Cada fase transforma la
  representación del programa y reporta sus errores al módulo común <code>ErrorReporter</code>. Si una fase termina con
  errores, el pipeline se detiene, porque la fase siguiente necesita una entrada válida.</p>
  <div class="diagram">{architecture_svg()}</div>
  <figcaption>Diagrama de arquitectura: fases, datos intercambiados y módulos compartidos (docs/architecture.png)</figcaption>
  {table(["Fase", "Entrada", "Salida", "Responsabilidad", "Módulo"], [
      ("Lexer", "Archivo fuente", "Lista de tokens", "Tokenización (completada en 2026-1)", "<code>lexer.py</code>"),
      ("Parser", "Lista de tokens", "AST", "Validar sintaxis, construir el árbol, recuperar errores", "<code>parser.py</code>, <code>ast_nodes.py</code>"),
      ("Análisis semántico", "AST", "AST anotado + tabla de símbolos", "Tipos, alcance, referencias, firmas de comandos", "<code>semantic_analyzer.py</code>, <code>symbol_table.py</code>"),
      ("Ejecución", "AST anotado", "Salida del programa + estado del dron", "Interpretar sentencias y comandos", "<code>interpreter.py</code>, <code>drone.py</code>"),
  ])}
  <h3>Interfaz entre fases</h3>
  <p>La función <code>compile_source</code> de <code>main.py</code> encadena las fases: ejecuta el lexer, convierte sus
  errores al formato común y solo si no hay errores construye el AST; después corre el análisis semántico y, si tampoco hay
  errores, el intérprete. La usan tanto la línea de comandos como <code>tests/test_runner.py</code>, de modo que las pruebas
  ejercitan exactamente el mismo pipeline que el usuario. El código fuente completo y la estructura de carpetas están en el
  repositorio: <span class="mono" style="font-size:8pt;word-break:break-all">{REPO}</span>.</p>
</section>

<section class="chapter">
  <h2>{marker("s5")}<span class="n">5</span>Implementación</h2>
  <h3>{marker("s5_1")}<span class="n">5.1</span>Parser y Construcción del AST</h3>
  <p><strong>Estrategia:</strong> analizador sintáctico descendente recursivo LL(1). Cada método del parser corresponde a
  una producción de la gramática y la elección de la regla se hace con el token actual, sin retroceso. El único punto que
  mira un token adicional es <code>IDENT '='</code>, que distingue una asignación de una expresión.</p>
  <p>Las expresiones usan un nivel de la gramática por cada nivel de precedencia. Todos los operadores binarios comparten
  un mismo método auxiliar que construye nodos <code>BinaryOp</code> asociativos a la izquierda:</p>
  {_snip3}
  <h4>Nodos del AST</h4>
  <p>Los nodos son <code>dataclasses</code> con línea y columna. Las expresiones heredan de <code>Expr</code>, que agrega el
  atributo <code>tipo</code> que llena el análisis semántico (AST anotado).</p>
  {_snip4}
  <div class="avoid">
  <h4>AST de un programa de ejemplo</h4>
  {code_block(ast_example, "drs")}
  <div class="diagram">{ast_svg(ast_example)}</div>
  <figcaption>AST anotado con tipos generado por el parser y el analizador semántico (docs/ast_ejemplo.png)</figcaption>
  </div>
  <h4>Manejo de errores del parser</h4>
  <ul class="list">
    <li><strong>Paréntesis y llaves no balanceados:</strong> el mensaje indica qué símbolo falta y dónde se abrió.</li>
    <li><strong>Palabras clave mal ubicadas:</strong> <code>veces;</code>, <code>sino</code> sin <code>si</code>, palabra
    reservada usada como nombre, funciones anidadas.</li>
    <li><strong>Falta de separadores</strong> (<code>;</code> y <code>,</code>): el <code>;</code> faltante se señala justo
    después del último token válido.</li>
    <li><strong>Recuperación por sincronización:</strong> se descartan tokens hasta <code>;</code>, hasta una palabra que
    inicia sentencia o hasta <code>}}</code>. Si se descarta un <code>{{</code> se salta el bloque completo para no generar
    errores en cascada.</li>
  </ul>

  <h3>{marker("s5_2")}<span class="n">5.2</span>Análisis Semántico y Tabla de Símbolos</h3>
  <p>El analizador recorre el AST con el patrón Visitor en <strong>dos pasadas</strong>. En la primera registra todas las
  funciones, lo que permite la recursión y llamar a una función declarada más abajo. En la segunda analiza cada sentencia,
  calcula el tipo de cada expresión y la anota en el nodo.</p>
  {_snip5}
  <h4>Validaciones semánticas implementadas</h4>
  {table(["Validación", "Ejemplo", "Resultado"], validations, "compact")}
  <p>Para verificar que una función con tipo de retorno siempre retorne, se analiza el flujo de su cuerpo: un bloque
  retorna si alguna de sus sentencias retorna, y un <code>si</code> retorna solo si sus dos ramas lo hacen.</p>

  <h3>{marker("s5_3")}<span class="n">5.3</span>Intérprete</h3>
  <p><strong>Intérprete directo:</strong> recorre el AST anotado con el patrón Visitor, ejecuta cada nodo en memoria y
  usa entornos encadenados. Cada llamada a función crea un entorno cuyo padre es el global (alcance léxico) y cada bloque
  crea un entorno hijo. <code>retornar</code> se implementa con una excepción interna que transporta el valor.</p>
  {code_block(py_segment("src/interpreter.py", "Interpreter.eval_Call"), "py", "Llamada a función: argumentos por valor, entorno local y límite de recursión", "src/interpreter.py")}
  <p>Los comandos del dron se delegan a <code>DroneSimulator</code>, que mantiene la posición (x = este, y = norte), la
  altura, el rumbo y la batería (0.25 % por metro recorrido). El simulador es <strong>determinista</strong>: la distancia
  al obstáculo se calcula respecto a una pared simulada en y = 40 m, así las salidas son repetibles y se pueden verificar
  en las pruebas.</p>

  <h3>{marker("s5_4")}<span class="n">5.4</span>Manejo Unificado de Errores</h3>
  {_snip6}
  {table(["Fase", "Errores que detecta", "Comportamiento"], [
      ("<code>LEXICO</code>", "Símbolo desconocido, cadena o comentario sin cerrar, escape inválido", "Acumula todos y continúa"),
      ("<code>SINTAXIS</code>", "Paréntesis/llaves sin balancear, falta de ';', palabra clave mal ubicada", "Recupera por sincronización"),
      ("<code>SEMANTICO</code>", "Tipos, no declarados, redeclaración, argumentos, retornos, comandos", "Acumula todos; evita cascadas"),
      ("<code>EJECUCION</code>", "División por cero, mover sin despegar, batería agotada, recursión infinita", "Detiene la ejecución"),
  ])}
</section>

<section class="chapter">
  <h2>{marker("s6")}<span class="n">6</span>Demostración Funcional</h2>
  <h3>{marker("s6_1")}<span class="n">6.1</span>Ejecución con Programa Válido Completo</h3>
  <p><strong>Entrada:</strong> <code>tests/valid/mision_completa.drs</code>. El programa cubre los requisitos de la
  especificación para un fuente válido complejo:</p>
  <div class="checks">
    <div>Funciones con parámetros y retorno</div><div>Variables locales y globales</div>
    <div>Control de flujo anidado</div><div>Expresiones aritméticas y comparativas</div>
  </div>
  {code_block(read("tests/valid/mision_completa.drs"), "drs", "Misión de patrullaje con funciones, globales, ciclos anidados y sensores", "tests/valid/mision_completa.drs")}
  <p><strong>Ejecución del pipeline completo:</strong></p>
  {terminal("python src/main.py tests/valid/mision_completa.drs", strip_header(out_mision), "Salida real del pipeline: tabla de símbolos, verificación y ejecución de la misión")}
  {callout("Las dos vueltas del cuadrado regresan al origen (rumbo 0° tras 4 giros de 90°), las fotos se toman en la "
           "segunda vuelta, el dron se detiene a 4 m del obstáculo (y = 36) y vuelve a la base con 38 % de batería: "
           "160 m patrullados y 3 fotos, exactamente lo que indica el programa.", "ok")}

  <h3>{marker("s6_2")}<span class="n">6.2</span>Errores Sintácticos Detectados</h3>
  <p><strong>Entrada:</strong> <code>tests/invalid/syntax_errors.drs</code>, con paréntesis no balanceados, falta de punto
  y coma y palabras clave mal ubicadas. Gracias a la recuperación por sincronización se reportan
  <strong>todos</strong> los errores en una sola compilación. Cada error muestra la línea del archivo y un <code>^</code>
  en la columna exacta, por lo que la salida incluye el código fuente que lo provoca.</p>
  {terminal("python src/main.py tests/invalid/syntax_errors.drs", strip_header(out_syntax))}

  <h3>{marker("s6_3")}<span class="n">6.3</span>Errores Semánticos</h3>
  <p><strong>Entrada:</strong> <code>tests/invalid/semantic_errors.drs</code>: variable no declarada, función llamada con
  número incorrecto de argumentos, asignación a una función, redeclaración, función inexistente y errores propios del
  dominio (asignar a un sensor, comando sin dirección).</p>
  {terminal("python src/main.py tests/invalid/semantic_errors.drs --quiet", out_semantic)}
  <p><strong>Entrada:</strong> <code>tests/invalid/undefined_variables.drs</code>: identificadores no declarados y uso
  fuera de su alcance (variable de bloque, variable del ciclo <code>para</code> y parámetro de función).</p>
  {terminal("python src/main.py tests/invalid/undefined_variables.drs --quiet", out_undef)}

  <h3>{marker("s6_4")}<span class="n">6.4</span>Errores de Tipo</h3>
  <p><strong>Entrada:</strong> <code>tests/invalid/type_errors.drs</code>: operación inválida entre tipos
  (<code>texto + entero</code>), retorno de tipo incorrecto, inicialización con un tipo incompatible, condición no booleana,
  función que no retorna en todos los caminos y argumentos de tipo incorrecto.</p>
  {terminal("python src/main.py tests/invalid/type_errors.drs --quiet", out_types)}

  <h3>{marker("s6_5")}<span class="n">6.5</span>Errores en Tiempo de Ejecución</h3>
  <p>Un programa semánticamente correcto todavía puede fallar al ejecutarse. El intérprete detiene la ejecución y reporta
  la fase <code>EJECUCION</code> con la línea y columna del nodo que falló.</p>
  {terminal("python src/main.py tests/invalid/runtime_errors.drs", strip_header(out_runtime), "División por cero: la salida previa al error sí se produce")}
  {terminal("python src/main.py tests/invalid/drone_errors.drs --quiet", out_drone, "Error del dominio: mover con el dron en tierra")}
  {terminal("python src/main.py tests/invalid/recursion_errors.drs --quiet", out_recursion, "Recursión sin caso base")}
  {terminal("python src/main.py tests/invalid/mixed_errors.drs --quiet", out_lex, "Los errores léxicos del semestre anterior ahora usan el mismo formato unificado")}

  <h3>{marker("s6_6")}<span class="n">6.6</span>Salida Generada y Suite de Pruebas</h3>
  <h4>Funciones, alcance y ejemplos</h4>
  <div class="two">
    {terminal("python src/main.py tests/valid/funciones.drs --quiet", out_funciones, "La local 'escala' oculta a la global sin modificarla")}
    {terminal("python src/main.py examples/primos.drs --quiet", out_primos, "examples/primos.drs")}
  </div>
  <h4>Suite de pruebas automáticas</h4>
  <p><code>tests/test_runner.py</code> ejecuta todos los programas. Los válidos deben producir exactamente la salida de su
  archivo <code>.expected</code>. Los inválidos declaran en su encabezado la fase y los errores esperados
  (<code>// ESPERA: SEMANTICO</code>), y se verifica la fase, la cantidad y el orden de los mensajes.</p>
  {terminal("python tests/test_runner.py", out_tests, f"{n_pass} de {n_total} pruebas aprobadas")}
</section>

<section class="chapter">
  <h2>{marker("s7")}<span class="n">7</span>Conclusiones</h2>
  <div class="member-c"><div class="avatar">MT</div><div><div class="who">{TEAM[0][0]}</div><div class="role">{TEAM[0][2]}</div>
  <p>Implementar el parser me hizo entender cómo la gramática se traduce casi directamente a código: cada producción es un
  método y la precedencia de los operadores aparece sola al encadenar un nivel por operador. El reto más grande fue la
  recuperación de errores: sincronizar demasiado pronto producía errores en cascada y sincronizar tarde ocultaba errores
  reales. Saltar bloques completos y seguir usando una palabra reservada como nombre permitió reportar un error por cada
  problema real. Integrar las fases con un único <code>compile_source</code> también simplificó las pruebas.</p></div></div>
  <div class="member-c"><div class="avatar">GT</div><div><div class="who">{TEAM[1][0]}</div><div class="role">{TEAM[1][2]}</div>
  <p>La tabla de símbolos con una pila de alcances hizo visible por qué una variable deja de existir al salir de un bloque y
  cómo una local puede ocultar a una global. Lo más interesante fue el sistema de tipos: decidir qué conversiones son
  implícitas (solo entero a decimal) y evitar los errores en cascada con un tipo "desconocido". Comprobar que una función
  retorna en todos los caminos me mostró que el análisis semántico también razona sobre el flujo del programa.</p></div></div>
  <div class="member-c"><div class="avatar">AV</div><div><div class="who">{TEAM[2][0]}</div><div class="role">{TEAM[2][2]}</div>
  <p>Escribir el intérprete fue la culminación del trabajo: ver una misión DroneScript ejecutarse sobre el dron simulado,
  con posición, rumbo y batería, conectó todo lo anterior. Hacer el simulador determinista fue clave para poder verificar la
  salida exacta con archivos <code>.expected</code>. Las pruebas con errores en cada fase obligaron a que los mensajes fueran
  claros y a que cada error apuntara a la línea y columna correctas.</p></div></div>
  <h3>Trabajo Futuro</h3>
  <ul class="list">
    <li>Arreglos y estructuras (los delimitadores <code>[ ]</code> ya se reconocen en el lexer) para listas de waypoints.</li>
    <li>Manejadores de eventos (<code>al_detectar</code>, <code>al_bateria_baja</code>), ya reservados en el lexer, como
    bloques que el intérprete dispare según el estado del dron.</li>
    <li>Generación de código hacia un SDK de drones real o a Python, reutilizando el AST anotado.</li>
    <li>Optimizaciones sobre el AST: plegado de constantes y eliminación de código inalcanzable.</li>
    <li>Sugerencias de corrección en los mensajes de error (p. ej. nombres parecidos a una variable no declarada).</li>
  </ul>

  <h2 style="margin-top:28px">{marker("s8")}<span class="n">8</span>Referencias</h2>
  <div class="refs">
    <p>[1] Aho, A. V., Lam, M. S., Sethi, R. y Ullman, J. D. (2007). <em>Compilers: Principles, Techniques, and Tools</em> (2ª ed.). Pearson Addison-Wesley.</p>
    <p>[2] Nystrom, R. (2021). <em>Crafting Interpreters</em>. Genever Benning. https://craftinginterpreters.com</p>
    <p>[3] Parr, T. (2013). <em>The Definitive ANTLR 4 Reference</em>. Pragmatic Bookshelf.</p>
    <p>[4] Appel, A. W. (2002). <em>Modern Compiler Implementation in Java</em> (2ª ed.). Cambridge University Press.</p>
    <p>[5] Python Software Foundation. (2024). <em>dataclasses — Data Classes</em>. https://docs.python.org/3/library/dataclasses.html</p>
    <p>[6] Python Software Foundation. (2024). <em>ast — Abstract Syntax Trees</em>. https://docs.python.org/3/library/ast.html</p>
  </div>
  <div class="endnote">Documento generado como entrega final del Proyecto Integrador Semestral.<br>
  Universidad Autónoma de Tamaulipas · Facultad de Ingeniería Tampico · Programación de Sistemas de Base 2 · 2026-2</div>
</section>
"""
    return (f'<!doctype html><html lang="es"><head><meta charset="utf-8"><title>DroneScript — Entregable final</title>'
            f'<style>{CSS}</style></head><body>{body}</body></html>')


# ================================ generación ================================

def find_chrome() -> str:
    for c in CHROME_CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c if Path(c).exists() else shutil.which(c)
    raise SystemExit("No se encontró Chrome/Edge para imprimir el PDF.")


def print_pdf(chrome: str, html_file: Path, pdf_file: Path) -> None:
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf_file}", html_file.as_uri()],
                   check=True, capture_output=True)


def screenshot_svg(chrome: str, svg: str, png: Path) -> None:
    m = re.search(r'width="(\d+)" height="(\d+)"', svg)
    w, h = int(m.group(1)), int(m.group(2))
    page = OUT_DIR / f"_{png.stem}.html"
    page.write_text(f'<!doctype html><html><body style="margin:0;background:#fff">{svg}</body></html>', encoding="utf-8")
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                    f"--window-size={w},{h}", f"--screenshot={png}", page.as_uri()], check=True, capture_output=True)
    page.unlink()


def section_pages(pdf_file: Path) -> dict:
    try:
        import fitz  # PyMuPDF (opcional)
    except ImportError:
        print("PyMuPDF no está instalado: el índice se genera sin números de página.")
        return {}
    pages = {}
    with fitz.open(pdf_file) as doc:
        for i, page in enumerate(doc, 1):
            for key in re.findall(r"@@(s[\d_]+)@@", page.get_text()):
                pages.setdefault(key, str(i))
    return pages


def main() -> None:
    chrome = find_chrome()
    docs = ROOT / "docs"
    html_file = OUT_DIR / "entregable_final.html"
    pdf_file = docs / "entregable_final.pdf"

    # 1ra pasada: sin números en el índice; 2da pasada: con los números encontrados
    html_file.write_text(build_html({}), encoding="utf-8")
    print_pdf(chrome, html_file, pdf_file)
    pages = section_pages(pdf_file)
    if pages:
        html_file.write_text(build_html(pages), encoding="utf-8")
        print_pdf(chrome, html_file, pdf_file)

    ast_example = 'funcion entero doble(entero n) {\n    retornar n * 2;\n}\nsi doble(3) > 5 {\n    mover norte doble(3);\n}'
    for name, svg in (("architecture", architecture_svg()), ("grammar_diagram", grammar_svg()),
                      ("ast_ejemplo", ast_svg(ast_example))):
        (OUT_DIR / f"{name}.svg").write_text(svg, encoding="utf-8")
        screenshot_svg(chrome, svg, docs / f"{name}.png")
    print(f"PDF generado: {pdf_file.relative_to(ROOT)}  (índice: {len(pages)} secciones localizadas)")


if __name__ == "__main__":
    main()

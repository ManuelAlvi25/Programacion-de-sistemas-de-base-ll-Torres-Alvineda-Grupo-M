# DroneScript — Compilador Completo

<img src="https://img.shields.io/badge/Python-3.10%2B-blue" alt="Python 3.10+"> <img src="https://img.shields.io/badge/pruebas-25%2F25-brightgreen" alt="25/25 pruebas">

Compilador educativo para **DroneScript**, un lenguaje imperativo en español para
programar misiones de drones. Incluye lexer, parser con AST, análisis semántico
con tabla de símbolos e intérprete que ejecuta la misión sobre un dron simulado.

## Información del Curso

- **Materia:** Programación de Sistemas de Base 2
- **Institución:** Universidad Autónoma de Tamaulipas — Facultad de Ingeniería Tampico
- **Semestre:** 2026-3
- **Profesor:** Muñoz Quintero Dante Adolfo

**Repositorio:** https://github.com/ManuelAlvi25/Programacion-de-sistemas-de-base-ll-Torres-Alvineda-Grupo-M/tree/main/Producto-Integrador

## Integrantes

| Nombre | Matrícula |
|---|---|
| Torres Alvineda Manuel de Jesús | 2223330201 |
| Turrubiates Mejía Gilberto | 2223330202 |
| Vega Anguiano Alexa Fernanda | 2173330004 |

## Descripción del Lenguaje

DroneScript es un lenguaje imperativo con tipos estáticos (`entero`, `decimal`,
`texto`, `booleano`), funciones, estructuras de control (`si`/`sino`,
`mientras`, `repetir … veces`, `para … desde … hasta`) y **comandos y sensores
de dron** como parte del lenguaje. Extensión: `.drs`

**Ejemplo:**

```
funcion entero factorial(entero n) {
    si n <= 1 {
        retornar 1;
    } sino {
        retornar n * factorial(n - 1);
    }
}

entero resultado = factorial(5);
imprimir("5! =", resultado);

despegar 15;
mientras !detectar_obstaculo && nivel_bateria > 30 {
    mover norte 5;
}
regresar_base;
```

## Fases del Compilador

1. **Lexer** (2026-1) — Tokenización ✅
2. **Parser** (2026-2) — Análisis sintáctico descendente recursivo y construcción del AST ✅
3. **Análisis Semántico** (2026-2) — Tipos, alcance, funciones y comandos del dron ✅
4. **Intérprete** (2026-2) — Ejecución del AST sobre un dron simulado ✅

## Cómo Ejecutar

### Requisitos

- Python 3.10 o superior. Sin dependencias externas (solo biblioteca estándar).

### Compilar y Ejecutar

```bash
# Clonar repositorio (el proyecto está en la carpeta Producto-Integrador)
git clone https://github.com/ManuelAlvi25/Programacion-de-sistemas-de-base-ll-Torres-Alvineda-Grupo-M.git
cd Programacion-de-sistemas-de-base-ll-Torres-Alvineda-Grupo-M/Producto-Integrador

# Ejecutar un programa (pipeline completo)
python src/main.py tests/valid/mision_completa.drs

# Ver también el AST anotado y la tabla de símbolos
python src/main.py tests/valid/factorial.drs --ast --symbols

# Ver los tokens (tabla, json o simple), como en la fase 1
python src/main.py examples/hola_dron.drs --tokens --format json

# Solo analizar, sin ejecutar
python src/main.py tests/valid/funciones.drs --check

# Solo la salida del programa
python src/main.py examples/primos.drs --quiet

# Ejecutar suite de pruebas
python tests/test_runner.py
```

## Estructura del Proyecto

```
Producto-Integrador/
├── README.md
├── src/
│   ├── main.py                 # Punto de entrada y pipeline
│   ├── tokens.py               # Definiciones de token
│   ├── lexer.py                # Analizador léxico (semestre anterior)
│   ├── utils.py                # Palabras reservadas, operadores, delimitadores
│   ├── parser.py               # ⭐ NUEVO: analizador sintáctico (descendente recursivo)
│   ├── ast_nodes.py            # ⭐ NUEVO: nodos del AST e impresión en árbol
│   ├── semantic_analyzer.py    # ⭐ NUEVO: análisis semántico
│   ├── symbol_table.py         # ⭐ NUEVO: tabla de símbolos con alcances
│   ├── interpreter.py          # ⭐ NUEVO: intérprete directo del AST
│   ├── drone.py                # ⭐ NUEVO: comandos, sensores y dron simulado
│   └── errors.py               # Manejo unificado de errores (todas las fases)
├── grammar/
│   └── DroneScript.g4          # Gramática formal (reglas sintácticas y léxicas)
├── tests/
│   ├── valid/                  # 10 programas válidos (+ salida esperada .expected)
│   ├── invalid/                # 11 programas con errores léxicos, sintácticos,
│   │                           #    semánticos, de tipo y de ejecución
│   ├── lexer/                  # Prueba de las 131 palabras reservadas
│   └── test_runner.py          # Suite de pruebas
├── docs/
│   ├── entregable_final.pdf    # Documento entregable
│   ├── architecture.png        # Diagrama de arquitectura del compilador
│   ├── grammar_diagram.png     # Árbol de producciones de la gramática
│   ├── ast_ejemplo.png         # AST de un programa de ejemplo
│   ├── design_decisions.md     # Decisiones de diseño
│   └── reporte/                # Fuente del PDF (generar_reporte.py)
└── examples/
    ├── hola_dron.drs
    ├── primos.drs
    └── busqueda_cuadricula.drs
```

## Tokens Reconocidos

- **Palabras reservadas (131):** 14 categorías del dominio (control, movimiento,
  dirección, GPS, sensores, cámara, batería, condicionales, comunicación,
  seguridad, entorno, IA, tipos de datos, eventos) + funciones
  (`funcion`, `retornar`, `imprimir`, `vacio`).
- **Operadores:** `+ - * / %`, `< > <= >= == !=`, `&& || !`, `=`
- **Delimitadores:** `( ) { } [ ] ; , :`
- **Literales:** enteros, decimales, cadenas con escapes (`\n \t \" \\`), identificadores.
- **Comentarios:** `// línea` y `/* bloque */`

## Construcciones del Lenguaje

| Construcción | Sintaxis |
|---|---|
| Declaración | `entero x = 5;` `decimal d;` `texto t = "hola";` `booleano b = verdadero;` |
| Asignación | `x = x + 1;` |
| Función | `funcion decimal area(decimal b, decimal h) { retornar b * h; }` (sin tipo = `vacio`) |
| Condicional | `si x > 0 { ... } sino si x == 0 { ... } sino { ... }` |
| Ciclos | `mientras cond { ... }` · `repetir 4 veces { ... }` · `para i desde 1 hasta 10 { ... }` |
| Salida | `imprimir("valor:", x);` |
| Comando de dron | `despegar;` `despegar 15;` `mover norte 10;` `rotar 90;` `ir_a(3, 4);` `tomar_foto("zona");` |
| Sensor (expresión) | `nivel_bateria`, `sensor_distancia`, `detectar_obstaculo`, `latitud`, `longitud`, `viento`... |

## Reportes de Error

El compilador reporta errores con ubicación exacta (línea, columna) en cada fase
y muestra la línea de código señalada:

```
[SINTAXIS] Línea 11, Columna 41: Se esperaba ')' para cerrar los parámetros de 'sumar', se encontró '{'
[SEMANTICO] Línea 21, Columna 12: Variable 'y' no declarada
[SEMANTICO] Línea 13, Columna 27: Operación inválida: no se puede sumar texto y entero
[EJECUCION] Línea 6, Columna 20: División por cero
```

## Documentación Completa

Ver `docs/entregable_final.pdf` para la especificación detallada, la arquitectura
y la demostración funcional, y `docs/design_decisions.md` para las decisiones de diseño.

## Resumen de Cambios Principales

| Aspecto | Semestre 2026-1 | Semestre 2026-2 |
|---|---|---|
| Alcance | Solo lexer | Compilador completo (lexer, parser, semántico, intérprete) |
| Archivos clave | `lexer.py`, `tokens.py` | + `parser.py`, `ast_nodes.py`, `semantic_analyzer.py`, `symbol_table.py`, `interpreter.py`, `drone.py` |
| Carpeta tests | 4 válidos, 4 inválidos (léxicos) | 10 válidos con salida esperada, 11 inválidos (léxico, sintaxis, semántico, tipo, ejecución), `test_runner.py` |
| Salida | Lista de tokens | Ejecución de la misión en un dron simulado |
| Gramática | Solo reglas léxicas | Reglas sintácticas + léxicas |
| Diagramas | — | Arquitectura, gramática y AST |

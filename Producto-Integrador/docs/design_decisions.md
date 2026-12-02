# Decisiones de diseño — DroneScript (fase 2)

Este documento registra las decisiones técnicas tomadas al completar el
compilador (parser, análisis semántico e intérprete) y su justificación.

## 1. Parser descendente recursivo escrito a mano (LL(1))

- **Decisión:** un método `parse_*` por producción de la gramática EBNF
  (`grammar/DroneScript.g4`), sin generadores (ANTLR) ni dependencias.
- **Por qué:** continúa la línea del lexer manual del semestre anterior, deja
  ver cómo cada regla se convierte en código y facilita mensajes de error en
  español con línea y columna exactas.
- **Predicción:** la sentencia se elige con el token actual. Solo hay un caso
  que mira un token más (`IDENT '='` distingue asignación de expresión), por
  lo que el parser es LL(1) salvo ese punto LL(2), sin retroceso.
- **Precedencia:** se codifica con un nivel de la gramática por operador:
  `||` < `&&` < `== !=` < `< > <= >=` < `+ -` < `* / %` < unario (`! -`).
  Todos los binarios son asociativos a la izquierda.

## 2. Recuperación de errores sintácticos en modo pánico

- Cada sentencia se analiza dentro de un `try`. Ante un error se reporta y se
  **sincroniza**: se descartan tokens hasta después de `;`, o hasta una
  palabra que inicia sentencia, o hasta `}`.
- Si en el descarte aparece un `{`, se salta el bloque completo. Así un error
  en el encabezado de una función produce **un** mensaje y no una cascada.
- Si se usa una palabra reservada como nombre (`entero si = 3;`), se reporta y
  se continúa usándola como nombre, para no generar errores secundarios.
- El `;` faltante se reporta en la columna inmediatamente posterior al último
  token válido, que es donde el programador debe escribirlo.

## 3. Comandos y sensores del dron como parte del lenguaje

- Las 131 palabras reservadas del lexer se conservan. En la fase 2 se decidió
  qué papel sintáctico tiene cada una:
  - **Comandos** (`despegar`, `mover`, `ir_a`, `tomar_foto`, ...) son
    sentencias con dirección y argumentos opcionales.
  - **Sensores** (`nivel_bateria`, `sensor_distancia`, `detectar_obstaculo`,
    ...) son expresiones de solo lectura con un tipo fijo.
  - Las demás palabras reservadas que no tienen semántica (p. ej. `entonces`,
    `fin`, `hacer`) producen el error *"palabra clave mal ubicada"*.
- La firma de cada comando (dirección requerida, cantidad y tipo de
  argumentos) vive en un solo lugar, `src/drone.py`, y la usan el parser, el
  analizador semántico y el intérprete.

## 4. Sistema de tipos estático

- Tipos: `entero`, `decimal`, `texto`, `booleano` y `vacio` (solo retorno).
- Todas las variables se declaran con tipo; asignar a una variable no
  declarada es error (evita errores de dedo que crearían variables nuevas).
- Única conversión implícita: `entero → decimal` (al asignar, al pasar
  argumentos y al retornar). `decimal → entero` es error de tipo.
- `+` suma números o concatena dos `texto`; `texto + entero` es error.
- Las condiciones de `si` y `mientras` deben ser `booleano` (no se aceptan
  números como verdadero/falso).
- `entero / entero` trunca hacia cero (como C); si algún operando es decimal
  el resultado es decimal.
- Para evitar errores en cascada, una expresión con error recibe un tipo
  "desconocido" que no vuelve a reportarse.

## 5. Alcance (scoping)

- Tres niveles: global, función (parámetros y variables del cuerpo comparten
  alcance) y bloque (`si`, `mientras`, `repetir`, `para`). La variable de un
  `para` solo existe dentro del ciclo.
- Una variable local puede ocultar a una global del mismo nombre.
- Las funciones se registran en una **primera pasada**: una función puede
  llamarse antes de su declaración en el archivo y puede ser recursiva.
- Las funciones solo se declaran en el nivel superior (no hay funciones
  anidadas) y ven las variables globales declaradas antes que ellas.
- Se verifica que una función con tipo de retorno retorne en **todos** los
  caminos (un `si` sin `sino` no garantiza retorno).

## 6. Intérprete directo del AST (en lugar de generar código)

- **Decisión:** se recorre el AST anotado con el patrón Visitor y se ejecuta.
- **Por qué:** el dominio de DroneScript es controlar un dron; el resultado
  útil es la ejecución de la misión, que se observa en un dron **simulado**
  determinista (posición, altura, rumbo, batería). Generar bytecode no
  agregaría valor observable para el alcance del curso.
- `retornar` se implementa con una excepción interna (`ReturnSignal`).
- Entornos encadenados: cada llamada crea un entorno cuyo padre es el global
  (alcance léxico); cada bloque crea un entorno hijo.

## 7. Errores en tiempo de ejecución

- División o módulo por cero.
- Errores del dominio: mover sin despegar, despegar en vuelo, altura
  negativa, batería agotada, cargar en vuelo.
- Protecciones: más de 200 llamadas anidadas (recursión infinita) o más de
  100 000 iteraciones de un ciclo detienen el programa con un error claro.

## 8. Manejo unificado de errores

- `ErrorReporter` (en `src/errors.py`) recibe errores de las cuatro fases con
  el formato `[FASE] Línea L, Columna C: mensaje` y muestra la línea de código
  con un indicador `^`.
- Cada fase acumula todos sus errores; el pipeline se detiene al terminar una
  fase con errores, porque las fases siguientes necesitan una entrada válida.
- Los errores léxicos del semestre anterior se convierten al formato común sin
  modificar el lexer.

## 9. Simulación determinista

- Los sensores devuelven valores calculados a partir del estado del dron
  (p. ej. `sensor_distancia` es la distancia a una pared simulada en y = 40 m),
  nunca aleatorios. Así las salidas son repetibles y se verifican con archivos
  `.expected` en la suite de pruebas.

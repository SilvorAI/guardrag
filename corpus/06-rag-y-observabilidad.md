# Generación aumentada por recuperación y observabilidad

## Qué resuelve la recuperación
Un modelo de lenguaje responde con lo que aprendió durante el entrenamiento y no
conoce documentos privados ni cambios recientes. La generación aumentada por
recuperación agrega un paso previo: se busca en un corpus propio los fragmentos
más parecidos a la consulta y se los entrega al modelo como contexto. Así la
respuesta queda anclada a documentos verificables y se pueden mostrar las
fuentes.

## Fragmentación
Los documentos se cortan en fragmentos porque el contexto es limitado y porque
la similitud se mide mejor sobre unidades temáticas. Cortar por encabezados
respeta la estructura del documento; el solapamiento entre fragmentos evita
perder una idea que queda partida al medio. Fragmentos muy chicos pierden
contexto, fragmentos muy grandes diluyen la señal de similitud.

## Embeddings y búsqueda
Cada fragmento se convierte en un vector. La similitud del coseno entre el
vector de la consulta y los de los fragmentos ordena los resultados. Si los
vectores están normalizados, el coseno equivale al producto punto, lo que
simplifica el cálculo. Es imprescindible que la consulta y el corpus se
vectoricen con el mismo modelo: mezclar espacios vectoriales produce resultados
sin sentido, y por eso conviene guardar el identificador del modelo junto al
índice y rechazar el arranque si no coincide.

## Umbral de similitud y fundamentación
Devolver siempre los mejores fragmentos, aunque sean malos, empuja al modelo a
inventar. Aplicar un umbral mínimo y responder que no hay información cuando
nada lo supera es preferible a una respuesta plausible y falsa. Verificar que la
respuesta cite identificadores de fragmentos realmente recuperados permite
marcar cuándo la respuesta no está fundamentada.

## Observabilidad
Un servicio con un modelo de lenguaje tiene costos y latencias variables, así
que la instrumentación no es opcional. Conviene registrar por consulta: el
identificador de correlación, la latencia total y la del proveedor, la cantidad
de fragmentos recuperados, el puntaje del mejor fragmento, si la respuesta quedó
fundamentada, los tokens consumidos y las banderas de los controles de
seguridad. Los registros deben ser estructurados para poder filtrarlos, y no
deben contener la pregunta completa si puede incluir datos personales.

Las métricas mínimas útiles son un contador de solicitudes por ruta y estado, un
histograma de latencia, un contador de tokens, un contador de bloqueos por
controles de seguridad y un contador de rechazos por límite de tasa. Con eso se
arman alertas por tasa de error, por latencia y por gasto.

# Decisiones de arquitectura (ADR)

Cada decisión indica el contexto, la opción elegida, las alternativas descartadas
y el costo que se acepta. Sirven de guion para justificar el diseño en la defensa.

---

## ADR-001 · FastAPI + Pydantic v2

**Contexto.** Hace falta una API HTTP con validación fuerte en el borde y
documentación navegable.
**Decisión.** FastAPI con Pydantic v2 y `extra="forbid"` en todos los modelos de
entrada.
**Alternativas.** Flask (habría que armar la validación a mano); Django REST
(demasiado peso para un servicio de dos endpoints).
**Consecuencias.** La validación es declarativa y testeable, y el esquema OpenAPI
se genera solo. Se deshabilita Swagger en producción para no publicar la
superficie de ataque.

## ADR-002 · Corpus versionado dentro del repositorio

**Contexto.** El dominio es acotado y fijo por consigna.
**Decisión.** Seis documentos Markdown en `corpus/`, escritos para el proyecto y
versionados en Git.
**Alternativas.** Descargar documentos externos en tiempo de ingesta (agrega una
dependencia de red y un riesgo de integridad); base de datos documental (complejidad
innecesaria).
**Consecuencias.** El corpus es reproducible y auditable, y cada cambio pasa por
revisión de código. No sirve para corpus grandes o que cambian seguido.

## ADR-003 · Índice vectorial en NumPy, persistido en disco

**Contexto.** Decenas o cientos de fragmentos.
**Decisión.** Matriz `float32` normalizada + producto punto; persistencia atómica
en `vectors.npy` + `chunks.jsonl` + `manifest.json`.
**Alternativas.** Qdrant o pgvector (otro servicio para operar y asegurar);
Chroma o FAISS (dependencias pesadas para el volumen real).
**Consecuencias.** Búsqueda exacta, sin aproximación, en microsegundos y sin
servicios extra. A partir de ~10⁵ fragmentos hay que migrar a un índice
aproximado; la interfaz `search()` está pensada para que el cambio no toque el
resto del código.

## ADR-004 · API keys con hash SHA-256 y scopes

**Contexto.** Autenticación máquina a máquina con pocos clientes.
**Decisión.** Claves opacas de 256 bits (`secrets.token_urlsafe(32)`), guardadas
sólo como SHA-256, comparadas con `hmac.compare_digest`, con lista de scopes.
**Alternativas.** JWT (no se necesita transportar claims y la revocación es más
difícil); OAuth2 con proveedor externo (desproporcionado); argon2id (pensado para
secretos de baja entropía elegidos por personas: con 256 bits aleatorios no
aporta y agrega latencia por request).
**Consecuencias.** Revocación inmediata borrando la entrada; sin identidad
federada ni expiración automática.

## ADR-005 · Guardrails por heurística, no por modelo

**Contexto.** Hay que mitigar inyección de prompt y fuga de información sin
duplicar el costo y la latencia de cada consulta.
**Decisión.** Reglas explícitas y auditables: normalización Unicode, plegado de
acentos, familias de patrones con umbral, canario en el system prompt, filtrado
de credenciales en la salida y validación de citas.
**Alternativas.** Un segundo LLM como clasificador (duplica costo, latencia y
superficie de ataque, y también se puede engañar); no filtrar nada (inaceptable).
**Consecuencias.** Costo cero y comportamiento explicable, a cambio de falsos
positivos (documentados) y de una evasión siempre posible. Por eso la contención
principal es arquitectónica: el servicio no tiene herramientas, no escribe nada y
no accede a datos de otros usuarios.

## ADR-006 · Rate limiting en memoria con cubo de fichas

**Contexto.** Una instancia, sin infraestructura adicional.
**Decisión.** Cubo de fichas por credencial autenticada, o por IP si no la hay,
con limpieza periódica del estado.
**Alternativas.** Ventana fija (permite el doble de tráfico en el borde entre
ventanas); Redis (dependencia extra que el alcance no justifica); rate limit en
un proxy (no existe proxy en el alcance).
**Consecuencias.** Tolera ráfagas cortas y limita el promedio. Con varias
réplicas el límite efectivo se multiplica por la cantidad de procesos: migrar a
Redis es el siguiente paso natural y está aislado detrás de la clase
`TokenBucketLimiter`.

## ADR-007 · Recuperación híbrida: denso + BM25 con fusión RRF

**Contexto.** La búsqueda vectorial pura siempre devuelve un "vecino más
cercano", aunque la consulta no tenga nada que ver con el corpus. Eso es
exactamente lo que empuja al modelo a alucinar.
**Decisión.** Dos recuperadores complementarios (coseno sobre embeddings y BM25
sobre un índice invertido) fusionados con *Reciprocal Rank Fusion*, más un gate
que decide si la consulta pertenece al dominio combinando tres señales: cobertura
IDF, cantidad de conceptos distintos que coinciden y puntaje denso.
**Alternativas.** Sólo denso con un umbral de coseno (no separa: medido sobre este
corpus, dentro de dominio da 0,09–0,24 y fuera 0,04–0,10, rangos que se pisan);
sólo BM25 (no captura paráfrasis); cobertura IDF sola (una consulta de dos
palabras donde pega una sola da una fracción engañosamente alta: "recomendame una
serie" alcanzaba 0,28, exactamente lo mismo que una consulta legítima).
**Consecuencias.** Medido con el set de `tests/test_retrieval_eval.py`: 14 de 15
consultas del dominio recuperan contexto y 10 de 10 ajenas se rechazan. El peor
caso aceptado tiene cobertura 0,43 y el mejor rechazado 0,28, así que el umbral
en 0,40 queda con margen a ambos lados. RRF evita normalizar puntajes de escalas
distintas. El costo es más código y cuatro parámetros que calibrar; la
calibración quedó fijada como test de regresión para que no se degrade sola.

## ADR-008 · Proveedores intercambiables de LLM y embeddings

**Contexto.** La consigna permite API externa o modelo local, y el pipeline de CI
no puede depender de credenciales ni de red.
**Decisión.** Patrón Strategy con tres clientes de LLM (`fake`, `anthropic`,
`openai`-compatible) y dos de embeddings (`hashing` local, `openai`).
**Alternativas.** LangChain o LlamaIndex (mucha superficie de dependencia y
abstracciones que ocultan justamente lo que hay que auditar); acoplarse a un
proveedor único (impide correr tests sin credenciales).
**Consecuencias.** Los tests corren offline y son determinísticos; se puede pasar
a Ollama o a una API externa cambiando variables de entorno. El costo es
quedarse con el denominador común de funciones entre proveedores.

## ADR-009 · Contenedor multietapa, sin root y de sólo lectura

**Contexto.** El contenedor comparte núcleo con el host.
**Decisión.** Build multietapa (las herramientas de compilación no llegan a la
imagen final), usuario 10001 sin shell, `chmod a-w` sobre el código, FS raíz de
sólo lectura con `/tmp` en tmpfs, todas las capacidades descartadas y
`no-new-privileges`. El índice se construye durante el build para que el runtime
no necesite escribir.
**Alternativas.** Imagen distroless (más estricta, pero complica depurar y el
healthcheck); ejecutar como root (inaceptable).
**Consecuencias.** El proceso no puede modificar su propio código ni persistir
nada. Reindexar en caliente requiere montar un volumen escribible, que es una
decisión consciente de despliegue.

## ADR-010 · Errores genéricos hacia afuera, detalle hacia el log

**Contexto.** Los mensajes de error son una fuente clásica de filtración.
**Decisión.** Jerarquía de errores de dominio con código estable, mensaje público
genérico y `request_id`; el detalle técnico va sólo al log estructurado.
**Consecuencias.** El cliente puede automatizar el manejo de errores por código y
reportar el `request_id` a soporte, sin que la respuesta revele rutas, versiones
ni trazas.

## ADR-011 · El encabezado forma parte del texto indexado

**Contexto.** El chunker corta por encabezados y los guarda como metadato,
separados del cuerpo. Eso hacía que los términos más discriminantes de cada
sección ("A01 Control de acceso roto") quedaran fuera del texto indexado: una
consulta por esos mismos términos no recuperaba su propia sección, y en BM25
ganaba otro fragmento por coincidencias casuales.
**Decisión.** Una propiedad `Chunk.search_text` que concatena encabezado y cuerpo
y se usa **sólo** para indexar (embeddings y BM25). El campo `text` queda intacto
para el prompt y para el fragmento que ve el usuario.
**Alternativas.** Meter el encabezado dentro de `text` (ensucia el snippet y
duplica información en el prompt, que ya lo recibe como atributo `seccion`);
indexar un campo aparte con peso propio (más maquinaria de la necesaria).
**Consecuencias.** El fragmento correcto pasó a rankear primero. La separación
entre "texto para indexar" y "texto para mostrar" es la misma que usan los
motores de búsqueda y deja lugar para sumar más señales al campo indexado.

## ADR-012 · Raíz por prefijo en lugar de lematizador

**Contexto.** El español flexiona mucho y la coincidencia exacta de token trata
"mitiga", "mitigación" y "mitigar" como términos sin relación.
**Decisión.** Además del token se indexa un prefijo marcado de cinco caracteres
("mitig~"). La variante coincide parcialmente y la coincidencia exacta sigue
puntuando más alto, porque activa los dos términos.
**Alternativas.** Un lematizador como spaCy o NLTK (modelo de idioma de cientos
de megabytes, otra dependencia en la imagen y en la cadena de suministro);
stemmer de Snowball (más preciso, pero agrega dependencia por una mejora chica en
un corpus de este tamaño).
**Consecuencias.** Recall notablemente mejor sin dependencias nuevas, a cambio de
colisiones ocasionales entre palabras que comparten prefijo. BM25 absorbe parte
del ruido, porque un prefijo frecuente recibe IDF bajo.

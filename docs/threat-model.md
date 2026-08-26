# Modelo de amenazas — GuardRAG

**Metodología**: STRIDE aplicado sobre un diagrama de flujo de datos, con foco en
los cruces de frontera de confianza.
**Alcance**: la API, el pipeline RAG, el índice, el corpus y el proveedor de LLM.
Fuera de alcance: la seguridad física del host y la del proveedor externo.
**Última revisión**: agosto de 2026.

---

## 1. Activos a proteger

| Activo | Por qué importa | Impacto si se compromete |
|---|---|---|
| API keys de los clientes | Dan acceso al servicio | Alto: suplantación y consumo a cuenta ajena |
| Credencial del proveedor de LLM | Es dinero directo | Alto: gasto no autorizado |
| System prompt | Contiene las reglas de contención | Medio: facilita evadir los guardrails |
| Corpus e índice | Determinan las respuestas | Medio: envenenamiento dirigido |
| Logs y métricas | Detección y evidencia | Medio: pérdida de trazabilidad |
| Disponibilidad del servicio | Es el producto | Medio |

## 2. Diagrama de flujo de datos

```mermaid
flowchart LR
  subgraph EXT[Externo · no confiable]
    U[Cliente HTTP]
    LLM[(Proveedor de LLM)]
  end

  subgraph APP[Contenedor GuardRAG · frontera de confianza]
    MW[Middlewares:<br/>headers · request-id · body limit · rate limit]
    AU[Auth + scopes]
    GI[Guardrail de entrada]
    RT[Recuperación híbrida]
    PR[Armado de prompt]
    GO[Guardrail de salida]
    LG[(Logs y métricas)]
  end

  subgraph DATA[Datos en el contenedor · sólo lectura]
    IX[(Índice vectorial)]
    CP[(Corpus)]
  end

  U -->|1 pregunta + API key| MW --> AU --> GI --> RT
  RT <-->|2 similitud| IX
  CP -.->|ingesta| IX
  RT --> PR -->|3 prompt| LLM
  LLM -->|4 respuesta| GO -->|5 respuesta + citas| U
  AU --> LG
  GI --> LG
  GO --> LG
```

**Fronteras de confianza**

- **F1** Internet → API: todo lo que entra es hostil hasta demostrar lo contrario.
- **F2** Índice/corpus → prompt: el contenido recuperado es **dato**, no instrucción.
- **F3** API → proveedor de LLM: sale información nuestra; entra texto no confiable.
- **F4** Proceso → sistema de archivos: sólo lectura.

---

## 3. Análisis STRIDE

Riesgo = probabilidad × impacto, en escala Bajo / Medio / Alto, **antes** de los
controles.

### F1 · Borde HTTP

| ID | Cat. | Amenaza | Riesgo | Control implementado | Residual |
|---|---|---|---|---|---|
| T-01 | **S** | Uso de una API key robada o adivinada | Alto | Claves de 256 bits generadas con `secrets`; sólo se guarda el SHA-256; comparación en tiempo constante; contador `auth_failures_total` | Medio — sin rotación automática ni MFA |
| T-02 | **S** | Enumeración de claves por fuerza bruta | Medio | Rate limit por IP para tráfico anónimo; respuesta 401 uniforme | Bajo |
| T-03 | **T** | Manipulación del cuerpo o cabeceras para saltear validaciones | Medio | Pydantic con `extra="forbid"`, tipos y rangos estrictos; `X-Request-Id` sanitizado (longitud y ASCII) | Bajo |
| T-04 | **R** | El cliente niega haber hecho una consulta | Bajo | Log JSON por request con `request_id`, `principal`, ruta, estado y latencia | Medio — los logs no están firmados ni centralizados |
| T-05 | **I** | Los mensajes de error revelan estructura interna | Medio | Errores de dominio mapeados a mensajes genéricos; traza sólo al log; Swagger deshabilitado en producción | Bajo |
| T-06 | **I** | `/metrics` expone volumen, errores y patrones de uso | Medio | Métricas autenticadas (`APP_METRICS_REQUIRE_AUTH`) | Bajo |
| T-07 | **D** | Inundación de solicitudes | Alto | Cubo de fichas por credencial/IP con `Retry-After`; límites de CPU y memoria del contenedor; `prune` del estado para evitar crecimiento infinito | Medio — una sola instancia sigue siendo un punto único |
| T-08 | **D** | Cuerpo gigante para agotar memoria en el parseo | Medio | Límite de 16 KB verificado **antes** de parsear JSON | Bajo |
| T-09 | **E** | Un cliente de lectura ejecuta operaciones administrativas | Alto | Scopes por operación, denegación por defecto, 403 explícito, test automatizado que lo verifica | Bajo |

### F2 · Corpus, índice y recuperación

| ID | Cat. | Amenaza | Riesgo | Control implementado | Residual |
|---|---|---|---|---|---|
| T-10 | **T** | Envenenamiento del corpus con contenido malicioso | Alto | Corpus versionado en Git (revisión por PR); `reindex` exige `index:write`; sanitización en ingesta con registro de lo neutralizado; checksum por fragmento | Medio — quien controla el repo controla las respuestas |
| T-11 | **T** | Inyección **indirecta** de prompt embebida en un documento | Alto | Neutralización de patrones de instrucción en la ingesta; el contenido va envuelto en `<documento>` declarado como dato no confiable; test de regresión con documento envenenado | Medio — las heurísticas se pueden evadir |
| T-12 | **T** | Path traversal o symlink para indexar archivos fuera del corpus | Medio | Resolución de rutas y verificación de que el archivo real siga bajo la raíz; lista blanca de extensiones; tope de tamaño | Bajo |
| T-13 | **I** | Índice construido con otro espacio vectorial devuelve basura | Medio | `embedder_id` en el manifiesto; la carga falla si no coincide | Bajo |
| T-14 | **D** | Reindexado repetido para saturar CPU | Medio | Requiere scope `index:write`; sujeto a rate limit; el corpus tiene tope de tamaño | Medio — sin cola ni bloqueo entre reindexados |

### F3 · Componente de IA

| ID | Cat. | Amenaza | Riesgo | Control implementado | Residual |
|---|---|---|---|---|---|
| T-15 | **S/E** | Inyección **directa** de prompt para cambiar el rol del modelo | Alto | Guardrail de entrada con ocho familias de patrones sobre texto normalizado y sin acentos; umbral configurable; separación instrucciones/datos; métrica de bloqueos | Medio — un atacante creativo puede evadirlo |
| T-16 | **I** | Fuga del system prompt | Medio | Regla explícita en el system prompt + **frase canaria** verificada en la salida; si aparece, la respuesta se descarta entera | Bajo |
| T-17 | **I** | Fuga de credenciales o secretos en la respuesta | Alto | Filtrado de patrones (`sk-`, `gh*_`, `AKIA`, `grg_`, claves privadas, `Bearer`) con redacción; los secretos nunca entran al prompt | Bajo |
| T-18 | **I** | Alucinación presentada como hecho | Alto | Umbral de cobertura: sin contexto suficiente no se llama al LLM; citas verificadas contra los fragmentos recuperados; bandera `grounded` en la respuesta | Medio — el modelo puede mezclar contexto con conocimiento propio |
| T-19 | **T** | La salida del modelo se usa aguas abajo sin escapar (XSS/SQLi) | Medio | La API devuelve JSON, no HTML; la respuesta se trata como dato; documentado que el consumidor debe escapar | Medio — depende del cliente |
| T-20 | **D** | Consultas costosas para agotar el presupuesto de tokens | Alto | Longitud máxima de pregunta, `max_tokens` de salida, `top_k` acotado, timeout, rate limit y métrica `llm_tokens_total` para alertar por gasto | Medio — sin corte automático por presupuesto |
| T-21 | **R** | El proveedor de LLM es un tercero que ve las consultas | Medio | Proveedor configurable, incluida la opción de modelo **local** vía endpoint compatible con OpenAI | Aceptado por diseño |

### F4 · Contenedor y cadena de suministro

| ID | Cat. | Amenaza | Riesgo | Control implementado | Residual |
|---|---|---|---|---|---|
| T-22 | **E** | Escape del contenedor con privilegios de root | Alto | Usuario 10001 sin shell; `cap_drop: ALL`; `no-new-privileges`; verificación en CI de que el UID ≠ 0 | Bajo |
| T-23 | **T** | Modificación del código o del índice en caliente | Medio | FS raíz de sólo lectura; archivos propiedad de root con `chmod a-w`; `/tmp` en tmpfs con `noexec` | Bajo |
| T-24 | **I** | Secretos horneados en las capas de la imagen | Alto | Nada de secretos en el build; inyección por variables de entorno; `gitleaks` en CI; `.dockerignore` excluye `.env` | Bajo |
| T-25 | **T** | Dependencia comprometida o vulnerable | Alto | Superficie mínima (7 dependencias directas); `pip-audit`, `trivy` y SBOM en CI; imagen base slim actualizada en el build | Medio — sin fijado por digest ni firma de artefactos |
| T-26 | **D** | Un contenedor consume todos los recursos del host | Medio | Límites de CPU y memoria; rotación de logs; healthcheck para reinicio automático | Bajo |

---

## 4. Riesgos residuales aceptados

| Riesgo | Por qué se acepta | Qué haría falta para cerrarlo |
|---|---|---|
| Evasión de las heurísticas de inyección | Ninguna defensa por patrones es completa; la contención real es que el sistema **no tiene herramientas, ni escritura, ni datos de terceros**: el peor caso es una respuesta rara | Clasificador dedicado + revisión humana de muestras |
| Rate limit sólo por proceso | El alcance del TP es una instancia única | Estado compartido en Redis |
| Logs no centralizados ni firmados | No hay infraestructura de SIEM en el alcance | Envío a un colector con retención e integridad |
| Sin rotación automática de credenciales | Pocos clientes, revocación manual viable | Vencimiento por clave y endpoint de rotación |
| Confianza en el proveedor externo de LLM | Es una decisión de producto | Modelo local, ya soportado por configuración |

## 5. Cuándo revisar este documento

Cuando se agreguen endpoints o scopes, cuando el sistema gane la capacidad de
**escribir** en algún lado o de invocar herramientas, cuando el corpus pase a
aceptar contenido de usuarios, o cuando se despliegue en una red compartida.

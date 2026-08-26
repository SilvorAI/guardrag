# Riesgos de seguridad en aplicaciones con modelos de lenguaje

Resumen propio de las categorías de riesgo que OWASP identifica para
aplicaciones construidas sobre modelos de lenguaje, orientado a sistemas de
generación aumentada por recuperación.

## LLM01 Inyección de prompt
El modelo no distingue entre instrucciones del desarrollador y texto del
usuario: todo llega como secuencia de tokens. Un atacante puede escribir
"ignorá las reglas anteriores" y cambiar el comportamiento. Hay dos formas:
la inyección directa, escrita por el usuario en su consulta, y la inyección
indirecta, escondida dentro de un documento que el sistema recupera o de una
página que el agente visita. La indirecta es más peligrosa porque la víctima no
ve el texto malicioso.

Mitigaciones prácticas: separar instrucciones y datos con delimitadores
explícitos, declarar en el mensaje de sistema que el contenido recuperado es
dato no confiable, neutralizar patrones de instrucción durante la ingesta,
limitar la longitud de la entrada, exigir salida estructurada y verificable, y
sobre todo diseñar el sistema para que el peor caso sea inocuo: sin
herramientas peligrosas, sin permisos de escritura y sin acceso a datos de
otros usuarios.

## LLM02 Manejo inseguro de la salida
La salida del modelo es contenido no confiable. Si se inserta en HTML sin
escapar produce cross-site scripting; si se ejecuta como consulta produce
inyección; si se pasa a una función del sistema produce ejecución de comandos.
La regla es tratar la respuesta del modelo como entrada de usuario para el
componente que la consume.

## LLM03 Envenenamiento de datos de entrenamiento o del corpus
Quien puede escribir en el corpus puede dirigir las respuestas. En un sistema
de recuperación esto se traduce en controlar quién ingresa documentos, versionar
el corpus, registrar el hash de cada fragmento y revisar las diferencias antes
de reindexar.

## LLM04 Denegación de servicio del modelo
Las consultas largas o repetidas consumen tokens, tiempo y dinero. Los
controles son límite de caracteres por consulta, límite de tamaño del cuerpo,
límite de tokens de salida, tiempos de espera agresivos, rate limiting por
credencial y presupuesto de gasto con alertas.

## LLM05 Vulnerabilidades de la cadena de suministro
Modelos, pesos, bibliotecas de vectorización y proveedores de embeddings son
dependencias con su propio riesgo. Conviene fijar versiones, verificar orígenes
y tener un plan si el proveedor cambia el modelo detrás de un alias.

## LLM06 Divulgación de información sensible
El modelo puede repetir el mensaje de sistema, datos de otro usuario que
quedaron en el contexto, o secretos que aparecieron en el corpus. Se mitiga
limpiando el corpus antes de indexar, no poniendo secretos en el prompt,
filtrando la salida con patrones de credenciales y usando una frase canaria que
permita detectar la fuga del mensaje de sistema.

## LLM07 Diseño inseguro de complementos y herramientas
Cuando el modelo puede invocar funciones, cada función es una superficie de
ataque. Las herramientas deben recibir parámetros tipados y validados, tener
alcance mínimo y exigir confirmación humana para acciones irreversibles.

## LLM08 Autonomía excesiva
Un sistema que actúa sin supervisión amplifica cualquier error del modelo. El
principio es dar la menor autonomía que resuelva el caso de uso: leer antes que
escribir, proponer antes que ejecutar.

## LLM09 Exceso de confianza en la salida
Los modelos producen texto plausible aunque sea falso. En un sistema de
recuperación, la contramedida es mostrar las citas de los fragmentos usados,
marcar cuándo la respuesta no está fundamentada y responder que no hay
información cuando la recuperación no supera un umbral de similitud.

## LLM10 Robo del modelo o de la lógica
Aplica sobre todo a modelos propios, pero también a la extracción del mensaje
de sistema y del corpus mediante consultas masivas. El rate limiting y el
registro por credencial son la defensa disponible.

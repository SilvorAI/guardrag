# OWASP Top 10 para aplicaciones web: resumen operativo

Esta ficha resume, en palabras propias, las diez categorías de riesgo más
frecuentes en aplicaciones web según la clasificación de OWASP de 2021, con foco
en qué controlar durante el desarrollo.

## A01 Control de acceso roto
Ocurre cuando la aplicación no verifica, en cada operación, que el usuario
autenticado tenga permiso sobre el recurso concreto que pide. Los síntomas
típicos son identificadores manipulables en la URL, endpoints administrativos
accesibles sin rol, y verificaciones hechas solamente en el frontend. La
mitigación central es denegar por defecto, resolver la autorización en el
servidor y comprobar la pertenencia del recurso, no sólo el rol del usuario.

## A02 Fallas criptográficas
Agrupa el uso de algoritmos obsoletos, claves incrustadas en el código, tráfico
sin cifrar y almacenamiento de contraseñas con funciones hash rápidas. La
recomendación es cifrar en tránsito siempre, usar funciones de derivación
lentas para contraseñas, y clasificar los datos para saber qué exige cifrado en
reposo.

## A03 Inyección (SQLi, XSS, command injection)
Aparece cuando datos no confiables se concatenan dentro de un intérprete: SQL,
comandos del sistema operativo, LDAP, expresiones de plantillas o consultas
NoSQL. La defensa efectiva es separar código de datos mediante consultas
parametrizadas y validar con listas de permitidos. El escapado manual es
frágil. En aplicaciones con modelos de lenguaje aparece una variante nueva: la
inyección de instrucciones en el prompt.

## A04 Diseño inseguro
Reúne los defectos que no se arreglan con mejor código porque están en el
diseño: falta de límites de uso, ausencia de segregación de confianza, flujos
de negocio sin controles de abuso. Se combate con modelado de amenazas
temprano, historias de abuso junto a las historias de usuario y patrones de
diseño seguros reutilizables.

## A05 Configuración de seguridad incorrecta
Servicios con credenciales por defecto, mensajes de error verbosos, cabeceras
ausentes, permisos excesivos en la nube o en el contenedor, y funcionalidades
de depuración activas en producción. La contramedida es una línea base
endurecida, repetible y verificada automáticamente en el pipeline.

## A06 Componentes vulnerables y desactualizados
Las dependencias directas y transitivas heredan sus vulnerabilidades a la
aplicación. Hace falta un inventario de componentes (SBOM, software bill of materials), análisis de composición de
software (SCA) en cada build, fijado de versiones y una política de actualización con
plazos según severidad.

## A07 Fallas de identificación y autenticación
Incluye contraseñas débiles permitidas, ausencia de segundo factor (MFA), sesiones
que no expiran, tokens predecibles y enumeración de usuarios en los mensajes de
error. Las respuestas de login deben ser indistinguibles entre usuario
inexistente y contraseña incorrecta.

## A08 Fallas de integridad de software y datos
Se refiere a instalar artefactos sin verificar su origen, deserializar datos no
confiables y pipelines de CI/CD sin control sobre quién publica. Se mitiga
firmando artefactos, fijando dependencias por hash y restringiendo permisos de
los ejecutores de CI.

## A09 Fallas de registro y monitoreo
Sin registros no hay detección ni respuesta ni evidencia forense. Los eventos
de autenticación, autorización, cambios de configuración y errores del lado
servidor deben registrarse con identificador de correlación, formato
estructurado y retención definida, cuidando de no volcar datos personales ni
secretos.

## A10 Falsificación de solicitudes del lado servidor (SSRF)
La sigla SSRF viene del inglés server-side request forgery. Sucede cuando el
servidor toma una URL controlada por el usuario y la consulta.
Permite alcanzar servicios internos y metadatos de la nube. La mitigación es
una lista de destinos permitidos, resolución de nombres controlada y bloqueo de
rangos privados.

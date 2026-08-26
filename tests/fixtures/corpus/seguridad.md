# Control de acceso

El control de acceso roto aparece cuando la aplicación no verifica en el
servidor que el usuario autenticado tenga permiso sobre el recurso solicitado.
La mitigación principal es denegar por defecto y comprobar la pertenencia del
recurso en cada operación, nunca solamente en la interfaz.

# Limitación de tasa

El algoritmo de cubo de fichas acumula permisos hasta una capacidad máxima y los
repone a ritmo constante, de modo que tolera ráfagas cortas y limita el promedio
de solicitudes. La respuesta de rechazo usa el código 429 con una cabecera que
indica cuántos segundos hay que esperar antes de reintentar la solicitud.

# Inyección de prompt

La inyección de prompt indirecta esconde instrucciones maliciosas dentro de un
documento que el sistema recupera, por lo que la víctima nunca ve el texto del
atacante. Se mitiga separando instrucciones de datos y neutralizando patrones de
instrucción durante la ingesta de documentos al índice.

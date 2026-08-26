# Modelado de amenazas con STRIDE

STRIDE es una taxonomía para buscar amenazas de forma sistemática sobre un
diagrama de flujo de datos. Se aplica a cada elemento del diagrama: procesos,
almacenes de datos, flujos y entidades externas, prestando especial atención a
los cruces de frontera de confianza.

## Las seis categorías

**Spoofing (suplantación).** Alguien se hace pasar por otra identidad. Se
contrarresta con autenticación: credenciales con entropía alta, verificación de
tokens y comparación en tiempo constante.

**Tampering (manipulación).** Modificación no autorizada de datos en tránsito o
en reposo. Se contrarresta con integridad: cifrado del transporte, sumas de
verificación, permisos de sólo lectura y sistemas de archivos inmutables.

**Repudiation (repudio).** Un actor niega haber realizado una acción. Se
contrarresta con registros de auditoría confiables, con marca de tiempo,
identificador de correlación y protección contra borrado.

**Information disclosure (divulgación).** Exposición de datos a quien no debe
verlos. Se contrarresta con cifrado, minimización de datos, mensajes de error
genéricos y filtrado de la salida.

**Denial of service (denegación).** Agotamiento de recursos. Se contrarresta
con cuotas, límites de tamaño, tiempos de espera, aislamiento de recursos y
degradación controlada.

**Elevation of privilege (elevación).** Obtener permisos que no corresponden. Se
contrarresta con autorización por operación, principio de mínimo privilegio,
separación de scopes y contenedores sin privilegios de root.

## Cómo se hace en la práctica
Primero se dibuja el sistema con sus fronteras de confianza. Después, para cada
elemento, se recorren las seis letras preguntando cómo podría fallar. Cada
amenaza se anota con su mitigación, su riesgo residual y quién la acepta. El
modelo se revisa cuando cambia la arquitectura, no una sola vez al inicio.

## Errores frecuentes
Modelar el sistema ideal en lugar del real; olvidar las fronteras internas;
listar amenazas sin decidir qué se hace con ellas; y no volver a mirarlo nunca
más. Un modelo de amenazas útil es corto, específico y vinculado a controles
verificables en el código o en el pipeline.

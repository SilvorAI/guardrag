# Autenticación de APIs, autorización y limitación de tasa

## Claves de API frente a tokens firmados
Una clave de API es un secreto opaco que el servidor compara contra su registro.
Es simple de implementar y fácil de revocar, pero no transporta información y
exige una consulta del lado servidor. Un token firmado transporta identidad y
permisos, evita la consulta pero es difícil de revocar antes de su expiración.
Para servicios internos o de máquina a máquina, con pocos clientes, la clave de
API es una elección razonable siempre que se generen con un generador
criptográficamente seguro y se almacenen sólo en forma de hash.

## Almacenamiento de credenciales
Si el secreto tiene mucha entropía, por ejemplo treinta y dos bytes aleatorios,
alcanza con un hash rápido como SHA-256, porque no existe diccionario posible.
Si el secreto lo elige una persona, hace falta una función lenta con sal como
argon2id o bcrypt para encarecer el ataque por fuerza bruta.

## Comparación en tiempo constante
Comparar cadenas con el operador de igualdad puede filtrar información: la
comparación termina en el primer carácter distinto y el tiempo de respuesta
varía. Las bibliotecas ofrecen funciones de comparación en tiempo constante que
deben usarse para cualquier secreto.

## Autorización por scopes
La autenticación responde quién sos; la autorización responde qué podés hacer.
Asociar a cada credencial una lista de permisos y exigir el permiso concreto en
cada operación permite separar lectura de escritura y limitar el daño de una
credencial filtrada. La verificación se hace del lado servidor, en el punto más
cercano a la operación.

## Distinción entre 401 y 403
El código 401 indica que faltan credenciales o son inválidas; el 403 indica que
la identidad es válida pero no tiene permiso. Confundirlos complica la
depuración y puede filtrar la existencia de recursos.

## Limitación de tasa
Los dos algoritmos habituales son la ventana deslizante y el cubo de fichas. El
cubo de fichas acumula permisos hasta una capacidad máxima y los repone a ritmo
constante: tolera ráfagas cortas y limita el promedio, que suele ser el
comportamiento deseado en una API.

Conviene limitar por credencial cuando la petición está autenticada y por
dirección de origen cuando no lo está, de modo que el tráfico anónimo no
consuma la cuota de los clientes legítimos. La respuesta de rechazo usa el
código 429 e incluye una cabecera que indica cuántos segundos esperar. En
sistemas con varias instancias, el estado debe vivir en un almacén compartido
porque el contador en memoria de cada proceso permitiría multiplicar el límite.

## Registro de eventos de seguridad
Los intentos fallidos de autenticación, los rechazos por permisos y los
rechazos por límite de tasa deben registrarse con identificador de correlación,
identificador de la credencial y origen, nunca con el secreto en claro.

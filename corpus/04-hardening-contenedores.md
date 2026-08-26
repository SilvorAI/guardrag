# Endurecimiento de contenedores

Un contenedor comparte el núcleo con el anfitrión: si el proceso corre como
root y algo se escapa, el impacto es alto. Estas son las prácticas que reducen
la superficie de ataque.

## Imagen mínima
Cuanto menos software haya adentro, menos vulnerabilidades hay para parchear.
Conviene partir de imágenes reducidas, evitar instalar compiladores y
herramientas de red en la imagen final, y usar construcción multietapa: una
etapa compila e instala dependencias y otra sólo copia el resultado.

## Usuario sin privilegios
El proceso debe correr con un usuario dedicado y un identificador numérico alto.
El usuario no necesita shell ni directorio personal escribible. Los archivos de
la aplicación pertenecen a root y el usuario de ejecución sólo tiene lectura:
así el proceso no puede modificar su propio código.

## Sistema de archivos de sólo lectura
Ejecutar con el sistema de archivos raíz en modo lectura y montar un espacio
temporal en memoria para lo poco que necesite escritura. Esto neutraliza buena
parte de las técnicas de persistencia.

## Capacidades y privilegios
Descartar todas las capacidades del núcleo y agregar solamente las
imprescindibles. Activar la bandera que impide obtener nuevos privilegios
durante la ejecución. Nunca usar el modo privilegiado ni montar el socket del
demonio de contenedores dentro del contenedor.

## Secretos
No van en la imagen ni en las instrucciones de construcción, porque quedan en
las capas y cualquiera que tenga la imagen puede leerlos. Se inyectan como
variables de entorno en tiempo de ejecución o mediante un gestor de secretos.

## Verificación en el pipeline
Analizar la imagen con un escáner de vulnerabilidades, generar el inventario de
componentes, fijar la versión base por digest y fallar la construcción cuando
aparecen vulnerabilidades críticas con parche disponible.

## Salud y límites
Definir una prueba de salud para que el orquestador reinicie instancias
degradadas, y establecer límites de memoria y CPU para que un contenedor no
afecte a los demás.

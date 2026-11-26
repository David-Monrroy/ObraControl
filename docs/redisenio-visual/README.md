# Revisión visual de ObraControl

## Análisis previo

La interfaz tenía una navegación consistente y una estructura clara por obra, espacio y superficie. Las principales dificultades eran los textos de ayuda de 10–11 px con poco contraste, las separaciones amplias entre secciones, la dispersión de datos relacionados y la competencia entre fórmulas e instrucciones. El resumen dedicaba mucho espacio a una ilustración decorativa.

## Cambios por componente

| Componente | Presentación actualizada |
| --- | --- |
| Navegación | Fondo nogal oscuro, acento madera, selección visible y barra lateral más compacta. Los enlaces mantienen su orden y destino. |
| Estilo general | Fondos marfil, tarjetas cálidas, bordes arena y tipografía local. Se redujeron márgenes, alturas y separaciones. |
| Resumen | Indicadores más compactos, tablas con mayor contraste y fotografía de construcción. Se utiliza el archivo indicado por la usuaria, `C:\Users\USER\Pictures\construccion.jfif`, copiado sin modificar su contenido. La imagen se presenta junto al texto en computador y debajo en móvil, conservando sus proporciones. |
| Obras y espacios | Tarjetas de superficie más compactas, con medidas y descuentos agrupados. Las estimaciones quedan cerradas inicialmente y se despliegan de forma independiente con «Ver estimaciones individuales», que muestra su cantidad. Se conservan las acciones y los totales del espacio. |
| Estimaciones | Campos agrupados en bloques con título, control y descripción. Los campos de material que aún no están habilitados no ocupan espacio innecesario. |
| Actividades | Se ocultan las fórmulas explícitas en la captura de datos y se retiran del detalle. Se mantienen las notas, parámetros, unidades y resultados. Los elementos utilizados por los scripts siguen presentes. |
| Consumos y reportes | Mayor contraste, lectura de cantidades y estados coherentes con la paleta. |
| Móvil | Menú original, tarjetas adaptables, vista previa inferior y controles legibles. No se cambian las rutas ni su secuencia. |

El tema está centralizado en `core/static/core/wood.css`. Las ayudas comunes están en `templates/core/_field_help.html`. El único cambio en el JavaScript funcional de acabados añade texto explicativo a los campos creados dinámicamente; no modifica valores, eventos, validaciones ni cálculos.

## Verificación

- 125 pruebas generales: correctas.
- 7 pruebas existentes de navegador: correctas, con flujos de medición, selección de actividades, acabados, consumos, pisos, drywall y eliminación.
- 1 prueba visual adicional: correcta en anchos de 1440, 1024 y 390 px, con las siete actividades de acabados.
- Sin desbordamiento horizontal de página en las pantallas revisadas. Las tablas conservan su desplazamiento interno.
- Sin errores JavaScript en las revisiones de navegador.
- Huellas de los archivos de lógica y las tablas de datos iguales a las registradas antes del rediseño.
- Contraste de las combinaciones principales revisadas: texto general 12,99:1; ayuda 5,62:1; navegación 10,20:1; botón principal 7,01:1; vista previa 6,98:1; superficie seleccionada 4,58:1. Estos valores corresponden a las combinaciones indicadas, no a una auditoría exhaustiva de accesibilidad.

Las pruebas de escritura y eliminación utilizan una base de datos independiente.

La actualización de tarjetas y desplegables se comprobó con las 125 pruebas generales y tres pruebas de navegador: apertura y cierre independiente con ratón y teclado, recarga con estimaciones cerradas, estado vacío, enlaces al detalle, medidas, descuentos, totales y pisos. Las pruebas de interacción se realizaron en computador y móvil. El desplegable utiliza el control nativo `details/summary`, sin modificar JavaScript ni lógica de cálculo.

Por solicitud posterior, los bloques «Cantidad final del espacio» y «Estimación total del espacio» se ocultan visualmente en el detalle del espacio. Sus datos y cálculos se conservan; las tarjetas de superficie y sus desplegables individuales siguen visibles y operativos.

## Capturas

- [Resumen anterior](resumen-antes.png) y [resumen actualizado](resumen-despues.png).
- [Estimación anterior](estimacion-antes.png) y [estimación actualizada](estimacion-despues.png).
- [Pañete en computador](plaster-1440.png) y [en móvil](plaster-390.png).
- [Drywall en computador](drywall-1440.png) y [en móvil](drywall-390.png).

## Lista de verificación

- [x] Secuencia y destinos de navegación conservados.
- [x] Información agrupada y espacios optimizados.
- [x] Paleta café y madera aplicada.
- [x] Fórmulas explícitas retiradas de la presentación de actividades.
- [x] Campos de actividad acompañados de instrucciones.
- [x] Datos, cálculos, validaciones y eventos conservados.
- [x] Verificación en computador, tableta y móvil.
- [x] Imagen del resumen sustituida por `construccion.jfif`, con su contenido original y presentación adaptable.

# Actividades de acabado de paredes

Implementadas a partir del documento proporcionado `rendimiento acabados.docx`.
Los consumos y rendimientos de sus ejemplos son ilustrativos: el usuario ingresa los de su producto.
Las seis actividades, incluyendo el pañete del documento `Formulas_Panete_Paredes_Simple.docx`, solo se ofrecen para superficies de tipo **Pared**.

## Datos y fórmulas

| Actividad | Datos solicitados | Fórmula base |
| --- | --- | --- |
| Raspado | Pared completa o zonas parciales con nombre, ancho y alto | Suma de áreas a raspar |
| Pañete de paredes | Pared completa o áreas parciales, espesor (m), dosificación 1:4 por defecto; producto Pañete automático | Área × espesor; volumen × 1,05; bultos = volumen con adicional ÷ R |
| Aplicación de Sika mortero | Sika mortero asignado automáticamente, capas, consumo en kg/m² por capa, kg por saco | Área neta × capas × consumo |
| Estuco de paredes | Estuco asignado automáticamente, capas, consumo en kg/m² por capa, kg por saco | Área neta × capas × consumo |
| Pintura de paredes | Pintura asignada automáticamente en litros, manos y rendimiento en m²/L por mano | Área neta × manos ÷ rendimiento |
| Instalación de zócalos en PVC | Zócalo en PVC asignado automáticamente, longitudes de pared, tramos sin zócalo con nombre y ancho y longitud comercial; referencia opcional | Suma de longitudes − suma de anchos sin instalación |

En todas se muestra **cantidad base + adicional del 5 % = total**.
En **Pintura de paredes**, el mismo total en litros también se muestra en **galones** y **cuñetes**: 1 galón = **3,785 L**; 1 cuñete = **5 galones = 18,925 L**. Ambas equivalencias incluyen el 5 % y se obtienen del valor exacto, sin elevar a envases enteros. Aparecen en la vista previa individual y conjunta, el detalle guardado, el espacio completo y los reportes, incluida la exportación Excel. Se muestran con hasta dos decimales, sin redondear. No se suman galones y cuñetes: son dos formas de expresar la misma cantidad.
Todas las actividades con materiales tienen un único producto asignado en la configuración interna (`Activity.material`). Aparece como un dato de solo lectura y se valida en el servidor, incluso si se envía otro identificador de producto. **Pañete de paredes** utiliza únicamente **Pañete**, con seguimiento del volumen en m³ en las nuevas estimaciones. Raspado continúa sin material. No se pueden agregar materiales adicionales a una estimación que ya tiene el suyo; los registros históricos con consumos o terminados conservan el producto original.

## Pañete: procedimiento del Word y precisión

1. Seleccionar una pared medida completa (su área neta incluye los descuentos guardados) o indicar áreas parciales con nombre, largo y alto. Las áreas no deben superponerse ni superar el área neta o las dimensiones de la pared.
2. Ingresar espesor del pañete en metros. La única dosificación para nuevas estimaciones es 1:4 y aparece seleccionada por defecto. El bloque explicativo de fórmulas se oculta en el formulario de pañete.
3. Volumen de mortero = área × espesor. Adicional = volumen × 0,05. Volumen total = volumen × 1,05.
4. **Bultos estimados = volumen base ÷ R**. **Bultos estimados con desperdicio (5 %) = volumen base × 1,05 ÷ R**. R se expresa en m³ de mortero colocado por bulto y se ingresa manualmente en cada estimación. Se conserva el resultado exacto, sin redondear hacia arriba.
5. Las conversiones de arena utilizan los **bultos con desperdicio**. Mezcla 1:3 (registros anteriores): latas = bultos × 3; baldes = bultos × 6. Mezcla 1:4: latas = bultos × 4; baldes = bultos × 8. Son dos expresiones de la misma arena; no se suman entre sí.
6. Arena en m³ = baldes × capacidad real del balde en litros ÷ 1000.

El ingeniero ingresa **R** y los **litros por balde** en el formulario de cada estimación; ambos campos son obligatorios y empiezan vacíos. No se incluyen valores supuestos ni se convierten dosificaciones a psi. Los parámetros se guardan en la estimación y se recuperan al editarla. Pueden modificarse en estimaciones en curso; los cálculos terminados conservan sus parámetros. Se presenta una sola tabla de resultados por superficie con **cemento en bultos** y **arena en latas**, ambos con el 5 % incluido. Las operaciones de volumen se mantienen internamente y no se muestran como resultado principal.

Todos los resultados de pañete se calculan con fracciones exactas y se muestran con hasta dos decimales, sin redondear. También se conservan las áreas parciales de hasta ocho decimales. Los resúmenes suman el cemento en bultos y la arena en latas, separados de los pañetes antiguos en kg. No se suman unidades diferentes.

Ejemplo: 10 m² × 0,015 m y R = 0,08 se muestran como **1,96 bultos** y **7,87 latas**, con el 5 % incluido. Los consumos se registran en dos campos independientes con hasta diez decimales; se admite 0 en uno de los materiales, siempre que el otro sea positivo. Se acumulan las entregas, se pueden editar y eliminar con confirmación y la diferencia final se calcula por ingrediente al terminar la actividad. Los consumos antiguos en m³ mantienen sus unidades y cantidades como historial y no se convierten automáticamente a ingredientes.
El área registrada de la pared no cambia. En raspado, el adicional es una previsión de trabajo.
En mortero se cuentan por separado las capas horizontales y verticales.
En zócalos se descuentan solo los tramos donde no se instala; una ventana con zócalo debajo no se descuenta automáticamente.

Los sacos, presentaciones y piezas se calculan dividiendo el material con el 5 % entre el contenido de la presentación, **sin redondear a unidades enteras**.
El resumen suma primero los materiales y agrupa presentaciones del mismo tamaño.
Se utilizan fracciones exactas para calcular estas equivalencias, que se muestran con hasta dos decimales, sin redondear ni ceros sobrantes. Las cantidades de material (base, adicional y total) usan la misma regla; las longitudes en metros conservan hasta tres. Las equivalencias se obtienen del cálculo preciso, antes del redondeo de visualización del material.
Las zonas parciales deben nombrarse, no superponerse y no exceder las dimensiones ni el área neta de la pared.
El sistema comprueba dimensiones y suma de áreas; no tiene posiciones geométricas para detectar superposiciones.

## Ejemplos comprobados

- Mortero: 35 m² × 2 capas × 1 kg/m² = **70 kg**; adicional **3,5 kg**; total **73,5 kg**; **3,67 sacos** de 20 kg. Cada capa aporta 35 kg.
- Estuco: 20 m² × 2 capas × 0,8 kg/m² = **32 kg**; adicional **1,6 kg**; total **33,6 kg**; **1,68 sacos** de 20 kg.
- Pintura: 35 m² × 2 manos ÷ 10 m²/L = **7 L**; adicional **0,35 L**; total **7,35 L**.
- Zócalos: 4 + 3 + 4 + 3 − 0,90 = **13,10 m**; adicional **0,655 m**; total **13,755 m**; equivalencia **5,73 piezas** de 2,40 m.

## Historial y edición

La fórmula y las medidas específicas quedan guardadas por estimación. Las estimaciones anteriores conservan el cálculo general y su porcentaje original, incluso si su actividad ahora tiene una fórmula específica.
Al editar una actividad nueva se conservan sus consumos. Un producto con consumos no se puede sustituir por otro.
Las estimaciones terminadas conservan sus cantidades y parámetros; permiten editar observaciones. Para volver a editar el cálculo se debe reabrir la actividad.
Los cambios de medida recalculan solo estimaciones vinculadas en curso, con confirmación. En zócalos se recalcula la longitud, incluso cuando el área de la pared no cambia.
Las zonas parciales conservan sus medidas; si una nueva dimensión de pared las hace inválidas, el cambio se bloquea para poder revisarlas primero.

## Configuración y verificación

`Activity.calculation_kind` identifica la fórmula; el catálogo se administra internamente. Las migraciones no modifican dimensiones, consumos ni cantidades históricas.
Las pruebas usan una base de datos temporal:

```powershell
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py test core.browser_checks core.browser_finishing_checks --noinput
```

Las comprobaciones de navegador requieren Playwright y Chrome; son opcionales para ejecutar el aplicativo.

# Exportación Excel de ObraControl

## Cómo usarla

1. Abre **Reportes**, selecciona la obra y el estado, y pulsa **Aplicar filtros**.
2. Pulsa **Descargar Excel**. El archivo incluye todas las estimaciones de materiales y trabajos de raspado del reporte filtrado, sin límite de paginación.

`ObraControl_reporte.xlsx` y `ObraControl_reporte_tres_hojas.xlsx` son copias de revisión de los datos locales disponibles al implementar este diseño. Para obtener datos actualizados, descarga nuevamente desde el aplicativo.

## Tres hojas con información esencial

| Hoja | Contenido |
| --- | --- |
| **Resumen** | Filtros, fecha, obras, espacios, superficies y estimaciones. Totales estimados y utilizados por material y unidad, diferencias cerradas o pendientes. Medidas netas separadas en Paredes, Pisos y Cielos rasos, por unidad y sin duplicar superficies. |
| **Superficies y medidas** | Obra, espacio, nivel, superficie y tipo. Largo, ancho, alto o cantidad directa según corresponda, partes de pisos divididos, cantidades brutas y netas. Descuentos con nombre, ancho, alto y área. |
| **Actividades** | Un bloque por estimación, con obra, espacio, superficie, actividad, estado y cantidad de obra guardada. Un renglón por material con estimado, utilizado y diferencia final. Equivalencias de sacos, galones y cuñetes cuando corresponda, e insumos esenciales. |

La segunda pestaña usa un nombre corto por el límite de 31 caracteres de Excel. Sus descuentos están dentro de esa misma hoja. Las superficies son las vinculadas a las estimaciones del reporte filtrado, agrupadas por obra y espacio. El resumen no cuenta varias veces una superficie que tiene más de una actividad. Las medidas actuales se distinguen de la cantidad histórica guardada en cada estimación.

Los totales de superficies solo suman mediciones del mismo **tipo y unidad**, con sus descuentos. Los registros antiguos de Otros elementos permanecen en su propio grupo y las mediciones pendientes de revisión se excluyen. Las fórmulas, cantidades individuales y totales de materiales conservan su funcionamiento.

### Precisión y lectura

- Cada material mantiene su unidad. En pañete se distinguen **cemento en bultos** y **arena en latas**; los consumos anteriores de mortero en m³ aparecen aparte y no se suman a estos materiales.
- Se preservan los resultados del aplicativo. Drywall muestra hasta tres decimales truncados, sin redondear. Las divisiones periódicas se conservan como fracciones exactas; las cantidades que Excel no representa con 15 cifras se guardan como texto exacto.
- Las diferencias representan **utilizado menos estimado**. En actividades pendientes siguen pendientes; un total de material solo se cierra cuando todas sus estimaciones están terminadas.
- **Sin registrar** identifica datos faltantes; **No aplica**, dimensiones no utilizadas. Un consumo cero se conserva como cero.
- Se omiten códigos internos, configuraciones antiguas y el historial completo de consumos, conservando los totales utilizados. Estos registros continúan disponibles en el aplicativo.

### Presentación

Paleta café, títulos destacados, bordes definidos, filas alternadas y diferencias con color. Enlaces entre las tres hojas y ajustes de impresión: el resumen corto cabe en una página y las superficies y estimaciones inician sus propios bloques impresos. No hay filas ni columnas inmovilizadas ni paneles divididos.

## Verificación

- Pruebas de filtros combinados, resultados vacíos, más de 150 estimaciones, varios materiales, descuentos, pisos en dos partes, parámetros, pañete, pintura, sacos, drywall y raspado sin materiales.
- Comparación de registros exportados con el reporte en pantalla; totales por material y unidad y cantidades de superficies sin duplicar.
- Descarga real en Chrome en computador y móvil, y apertura en Microsoft Excel.
- Exportación sin modificar los datos locales.

```powershell
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py test core.browser_excel_checks
```

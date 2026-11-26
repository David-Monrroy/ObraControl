# ObraControl

Aplicativo web local para estimar cantidades de materiales y comparar el cálculo con el consumo real en actividades de obra. Está pensado como primera versión funcional de un proyecto académico de Ingeniería Civil.

![Vista previa de ObraControl](docs/vista-previa.png)

## Acabados de pared

Las actividades **Raspado**, **Aplicación de Sika mortero**, **Estuco**, **Pintura** e **Instalación de zócalos en PVC** tienen formularios y fórmulas propios. Al seleccionarlas se muestran solo sus parámetros. Se separan la cantidad base, el **5 % adicional automático**, el total y las unidades comerciales para comprar. El raspado permite zonas parciales por pared; los zócalos descuentan anchos de tramos sin instalación y se calculan en metros. Las cantidades de sacos, presentaciones y piezas se muestran con hasta 2 decimales, sin redondearlas ni elevarlas a unidades enteras, tanto por pared como en el resumen del espacio.

Consulta las [fórmulas, ejemplos y reglas de edición](docs/actividades-pared.md). Los datos y cálculos anteriores se conservan. En estimaciones terminadas, el cálculo permanece guardado; para cambiarlo se debe reabrir la actividad.

### Pañete de paredes

Sigue el documento `Formulas_Panete_Paredes_Simple.docx`: elige pared completa o áreas parciales (largo × alto), indica el **espesor en metros**, el **rendimiento R (m³ por bulto)** y los **litros por balde**. La dosif  icación **1:4** se muestra como un dato fijo. Una sola tabla presenta **cemento en bultos** y **arena en latas**, ambos con el **5 % de desperdicio incluido**. Cemento = área × espesor × 1,05 ÷ R; arena = bultos × 4. Se calculan con valores exactos y se muestran con hasta 2 decimales, sin redondear ni elevar a enteros. El volumen se utiliza internamente para calcular; no se presenta como cantidad de material estimada.

El ingeniero ingresa manualmente el **rendimiento R** y la **capacidad del balde (L)** en cada estimación. Ambos son obligatorios y empiezan vacíos al crear una nueva estimación. Cada estimación guarda los valores utilizados y los recupera al editarla; en estimaciones en curso pueden modificarse para recalcular el resultado. Las estimaciones terminadas conservan su cálculo e historial.

Al pulsar **Registrar consumo** en pañete aparecen dos campos: **cemento utilizado (bultos)** y **arena utilizada (latas)**. Se admiten decimales; si solo se utilizó un material, se escribe 0 en el otro. Debe haber al menos una cantidad positiva. Las entregas se acumulan por separado y pueden editarse o eliminarse con confirmación. Al marcar la actividad como terminada, se muestra **utilizado − estimado** para cada material: un valor positivo indica exceso. Para modificar un consumo de una actividad terminada, primero se reabre. Los consumos anteriores registrados en m³ permanecen en su historial y en el Excel, identificados como registros anteriores, sin convertirlos ni sumarlos a los ingredientes.

Las demás actividades tienen **un material asignado automáticamente**: **Pintura → Pintura**, **Sika mortero → Sika mortero**, **Estuco → Estuco** y **Zócalos → Zócalo en PVC**. Instalación de tubería utiliza Tubería y vaciado utiliza Concreto. Raspado no utiliza material. Las estimaciones anteriores conservan su material e historial.

## Cómo se muestran los números

- La **coma** marca los decimales y **no se separan los miles**: cinco mil se ve `5000`, nunca `5.000`.
- No se muestran ceros sobrantes: `5`, `5,5`, `35,75`, `0,8`.
- **Cantidades de material** (kg, L, bultos, latas, láminas, galones, cuñetes, sacos y piezas): hasta **2 decimales**.
- **Medidas** (m, m² y m³): hasta **3 decimales**. Los datos que se digitan (rendimientos, espesor, contenido por presentación) se muestran completos.
- Nada se redondea al mostrar (`6,718` láminas se ve `6,71`). Por eso una diferencia puede variar 0,01 frente a restar las cifras visibles.
- Los cálculos y los datos guardados conservan su precisión. El Excel sigue las mismas reglas y usa el signo decimal configurado en Excel.

## Cielo raso: láminas de drywall

1. Guarda una superficie de tipo **Cielo raso**, con sus medidas y descuentos.
2. En **Estimaciones**, selecciona el espacio y esa superficie. La actividad **Cielo raso en drywall** y su producto se asignan automáticamente.
3. Revisa el resultado y guarda la estimación. Puedes registrar el consumo real en láminas y compararlo al terminar la actividad.

**Fórmula:** láminas = área neta guardada ÷ (1,22 × 2,44) = área neta ÷ 2,9768 m². No se añade desperdicio ni se redondea a láminas enteras. En pantalla y en Excel se muestran hasta 2 decimales, truncados sin redondear y sin puntos suspensivos. El cálculo conserva la cantidad exacta. La cifra representa la equivalencia por área; no calcula la distribución de cortes.

## Pisos: medición en m²

Los pisos se registran como superficies medidas, sin crear una actividad ni una estimación de materiales. En **Obras y espacios → Agregar superficie**, elige el tipo **Piso**. Se propone la medición por largo y ancho y aparece **Forma del piso**:

- **Un rectángulo:** área = ancho × largo.
- **Dos rectángulos:** área = (ancho 1 × largo 1) + (ancho 2 × largo 2). Las partes pueden tener medidas distintas y deben cubrir zonas diferentes del mismo piso.

Las medidas se guardan en una sola superficie y el espacio muestra sus **m² finales**. Si agregas áreas a descontar, se restan del total. Por ejemplo: 3 × 4 + 1,5 × 2 = **15 m²**; con un descuento de 1 m², el piso muestra **14 m²**. El área también se incluye en la cantidad final del espacio. Los pisos no aparecen como superficies seleccionables en nuevas estimaciones y **Piso vinílico** se retira de las actividades disponibles para nuevos registros.

Los registros anteriores de enchape o piso vinílico se conservan en su historial con su fórmula, material, unidades y consumos. Pueden consultarse y editarse como registros anteriores. Si existen estimaciones antiguas en curso vinculadas al piso, cambiar sus medidas requiere confirmar el recálculo; las terminadas conservan su cantidad y las dimensiones guardadas de sus partes.

## Iniciar en Windows

Haz doble clic en `iniciar.bat` y, cuando aparezca la dirección, abre **http://127.0.0.1:8000/** en el navegador. La primera ejecución crea el entorno, instala Django y prepara la base de datos. Se necesita Python 3.11 o superior y conexión a internet para instalar la dependencia la primera vez.

También puedes usar PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Para detener el servidor, presiona `Ctrl+C` en la ventana donde se está ejecutando.

## Recorrido de uso

1. Crea una **obra** y agrega sus **espacios** con los nombres que tú escribas, por ejemplo un aula o una oficina. Para identificar el espacio solo se piden nombre, bloque o nivel y notas. Haz clic en el nombre del espacio o en **Abrir espacio** para entrar a su página.
2. Dentro del espacio pulsa **Agregar superficie**. Registra un nombre libre y selecciona **Pared**, **Piso** o **Cielo raso** en **Tipo de superficie**. El tipo permite filtrar las actividades; al elegir Piso, el formulario propone la medición por largo y ancho y permite elegir uno o dos rectángulos. En **¿Qué vas a medir?** elige **Pared o superficie rectangular**, **Piso o superficie horizontal (largo × ancho)**, **Longitud** o **Cantidad medida directamente**. Solo aparecen las dimensiones necesarias. Las mediciones anteriores de volumen, conteo o paredes de una habitación conservan sus datos y cálculos; al editarlas debes elegir una opción disponible para actualizar sus medidas.
3. Si la superficie se mide por área, agrega las **áreas a descontar** con sus nombres, ancho y alto. La lista empieza vacía. Puedes agregar varias, editarlas o eliminarlas. El aplicativo muestra el total, los descuentos y el área final. Usa **Guardar y agregar otra** para continuar con otra superficie, o **Guardar** para volver al espacio.
4. Las actividades y los materiales disponibles los configura el programador. El catálogo no aparece en la interfaz de uso y su gestión está protegida.
5. Crea una **estimación** desde una superficie o pulsa **Crear estimación** dentro del espacio. El orden es **espacio → una superficie → actividad → cálculo**. Solo se permite una superficie por estimación: al marcarla, las demás se deshabilitan. Para elegir otra, desmarca la actual o pulsa **Limpiar**. La actividad está bloqueada hasta seleccionar una superficie; después aparecen solo las actividades compatibles con ella. Al elegir una actividad, su único material aparece automáticamente. Completa su rendimiento o consumo, capas y demás parámetros solicitados. Las medidas no se vuelven a ingresar. Al guardar se crea la estimación individual; los materiales de las distintas estimaciones se suman en el resumen del espacio.
6. Desde el detalle de cada estimación, ajusta los parámetros del material asignado y registra los consumos reales por fecha. Puedes hacer varios registros de consumo del mismo material. Cada estimación identifica tanto el espacio como la superficie. Para una actividad diferente, crea otra estimación con **Agregar nueva estimación**, que abre el formulario con el mismo espacio seleccionado.
7. Al terminar el trabajo, marca la actividad como **terminada**. El reporte mostrará la diferencia final entre cantidad utilizada y estimada. En **Reportes**, aplica los filtros de obra y estado y pulsa **Descargar Excel** para guardar el archivo `.xlsx` completo.

## Vista individual y resumen del espacio

Al abrir una obra, **Cantidad final del espacio** muestra las sumas separadas de **Paredes**, **Pisos** y **Cielos rasos**, una sola vez por superficie y con sus descuentos. Solo se suman entre sí las mediciones del mismo tipo y la misma unidad; por ejemplo, los m² de pared no se mezclan con los m² de piso o cielo raso. Los registros antiguos de **Otros elementos** conservan su propio grupo. Las mediciones que aún necesitan revisión quedan excluidas y se indica que el total es parcial.

Dentro de cada espacio se muestran las superficies con sus cantidades, descuentos y estimaciones individuales. Más abajo aparece **Estimación total del espacio**, que suma el material estimado y utilizado de las estimaciones registradas, agrupado por material. Una misma superficie puede tener varias actividades: sus materiales se suman en este reporte, mientras que su área solo se cuenta una vez en el total geométrico. La diferencia final del material se muestra cuando todas sus estimaciones están terminadas.

Ejemplo: dos superficies de 11 m² y 12 m² suman **23 m²** en el espacio. Si requieren 2,42 L y 2,64 L de pintura, cada una conserva su estimación y el resumen muestra **5,06 L** en total.

## Eliminar obras, espacios o superficies

Los botones con papelera permiten eliminar una obra desde su tarjeta o detalle, un espacio desde la lista de la obra o su propia página, y una superficie desde su tarjeta o formulario. Al pulsarlos se abre una confirmación con el nombre del elemento y la cantidad de registros relacionados que se eliminarán. Puedes cancelar, cerrar la ventana o presionar Escape para conservar los datos. La eliminación solo ocurre al pulsar **Sí, eliminar** y es permanente. Al eliminar un elemento también se eliminan los registros que contiene; la alerta muestra ese alcance antes de confirmar.

## Corregir medidas y conservar el historial

Corrige las medidas y los descuentos desde **Obra → Abrir espacio → Editar medidas** de la superficie. Si cambia la cantidad final de una superficie con estimaciones vinculadas en curso, el formulario pide marcar una casilla antes de recalcular sus materiales. Solo cambian sus propias estimaciones; las de otras superficies no se afectan. Los consumos registrados se conservan. Las estimaciones terminadas mantienen su cantidad guardada. Para cambiar de unidad cuando existen estimaciones vinculadas en curso, se crea otro elemento.

En los espacios de versiones anteriores, la medición existente se trasladó a una superficie dentro del mismo espacio, conservando nombre, dimensiones, descuentos y estimaciones. No se modifican sus cantidades guardadas, rendimientos, estados ni consumos. Si una medición ya estaba pendiente de revisión, sigue mostrando **Revisar medidas**. Al editar una estimación anterior en curso se toma la cantidad actual de su superficie, con un aviso en el formulario.

Antes de aplicar estos cambios se generó una copia de la base de datos en la carpeta `backups`.

La pintura de paredes muestra también el total en **galones** (3,785 L) y **cuñetes** (18,925 L), con el 5 % incluido y sin redondear a envases enteros. Las equivalencias aparecen por superficie, en el total del espacio y en los reportes. Se calculan con valores exactos y se muestran con hasta 2 decimales, sin redondear.

## Configuración interna para el programador

Las actividades y materiales se administran en **http://127.0.0.1:8000/admin/** con una cuenta de superusuario. Para crear tu cuenta personal, ejecuta:

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

En cada actividad configura nombre, unidad de obra, **superficies compatibles** y **material asignado**. Por ejemplo, pintura de paredes utiliza `m²`, tipo `Pared` y material `Pintura` en litros. Una actividad puede admitir varios tipos. El material se configura desde el panel interno y aparece como dato de solo lectura al estimar; si falta su configuración, no se guarda la estimación. Raspado se configura sin material. Los rendimientos se introducen en cada estimación.

El menú público y las ayudas ya no enlazan al catálogo. Las direcciones anteriores de catálogo, altas, ediciones y eliminaciones de actividades/materiales requieren superusuario; el panel de administración también restringe esos modelos al superusuario, incluso si un usuario de personal tiene otros permisos.

La actualización clasifica las superficies existentes cuando sus nombres identifican claramente paredes, pisos o techos; las demás conservan internamente el tipo anterior `Otro elemento`. Al editar una de estas superficies, debes seleccionar **Pared**, **Piso** o **Cielo raso** para actualizar su tipo. Los registros existentes se conservan sin modificar sus dimensiones. Las actividades iniciales conservan sus datos y reciben su compatibilidad correspondiente. Los cálculos históricos no se recalculan; una estimación terminada conserva su actividad aunque cambie la configuración.

## Cómo se calcula

- Pared o superficie rectangular: `ancho × alto`.
- Piso o superficie horizontal: `largo × ancho`.
- Todas las paredes de una habitación rectangular: `2 × (largo + ancho) × alto`.
- Cada área a descontar: `ancho × alto`.
- Área final: `área total − suma de áreas a descontar`.
- Longitud: `largo`.
- Volumen: `largo × ancho × alto`.
- Unidades o medición manual: `cantidad ingresada`.
- Si el rendimiento indica cuánto cubre una unidad de material: `cantidad de obra × aplicaciones ÷ rendimiento × (1 + adicional/100)`.
- Si el rendimiento indica material por unidad de obra: `cantidad de obra × aplicaciones × rendimiento × (1 + adicional/100)`.

Ejemplo: una superficie de 5 m de ancho por 3 m de alto tiene 15 m². Si agregas dos descuentos de 1 × 1 m y uno de 1 × 2 m, el total descontado es 4 m² y el área final es **11 m²**. Dos manos de pintura a 10 m²/L por mano, con 10 % adicional, dan **2,42 L estimados**. Si se registran 3 L utilizados y se termina la actividad, la diferencia final es **+0,58 L**.

Las áreas y cantidades se guardan con tres decimales. Los descuentos corresponden a una superficie en m² y deben sumar menos que el área total. El sistema verifica medidas positivas y nombres completos. Para un volumen o una longitud no se descuentan áreas.

Los cálculos son estimaciones configurables. El rendimiento real depende del producto, la superficie y las condiciones de aplicación. Para espacios irregulares, usa el área medida directamente. El resultado no sustituye una medición técnica ni una ficha de producto.

## Datos y alcance de esta versión

En el modo local, los registros se guardan en `db.sqlite3` dentro de esta carpeta. El uso local conserva su funcionamiento habitual. La versión publicada en **Railway** usa una base de datos independiente en un volumen persistente, acceso con contraseña, HTTPS y copias de respaldo al iniciar. Los datos locales y los de internet no se sincronizan automáticamente. Consulta [el acceso, la configuración y el procedimiento de actualización](docs/despliegue-railway.md).

El archivo Excel utiliza los mismos filtros de obra y estado del reporte en pantalla y contiene tres pestañas:

1. **Resumen:** obras, espacios, superficies, estimaciones y totales estimados y utilizados por material y unidad. Las cantidades de superficies se suman por tipo y unidad, contando cada superficie una sola vez y aplicando sus descuentos.
2. **Superficies y medidas:** obra, espacio, tipo, dimensiones actuales, partes del piso, cantidades brutas y netas, y descuentos con nombre y medidas.
3. **Actividades:** cada estimación con su superficie, estado, cantidad de obra guardada, materiales estimados y utilizados, diferencias, equivalencias y datos esenciales de cálculo. En pañete, cemento y arena permanecen separados; los consumos antiguos en m³ se identifican aparte.

El diseño prioriza los datos de uso práctico: omite códigos internos, configuraciones antiguas e historiales extensos. Los registros siguen guardados en el aplicativo. Las diferencias finales permanecen pendientes hasta terminar la estimación; en el resumen, hasta cerrar todas las estimaciones del material. No se suman materiales distintos ni unidades diferentes. Las cantidades se muestran igual que en pantalla (materiales con hasta dos decimales y medidas con hasta tres, sin redondear ni separar miles); las cantidades que exceden 15 cifras de precisión se guardan como texto. Los cálculos del aplicativo no se modifican.

Las tres hojas incluyen enlaces de navegación, encabezados café, bordes y filas alternadas. No tienen filas ni columnas inmovilizadas ni paneles divididos. Los datos faltantes se marcan como **Sin registrar**, las dimensiones que no corresponden como **No aplica**, y los consumos sin registros conservan el cero.

## Verificación

```powershell
.\.venv\Scripts\python.exe manage.py test
```

Las pruebas cubren fórmulas, descuentos múltiples, edición y eliminación, validación de dimensiones, selección de superficie, cálculos individuales, totales de superficies por tipo y unidad, totales por material, confirmación de cambios, protección de actividades terminadas, migración del historial, consumo y exportación Excel con filtros, precisión, historial y varios materiales.
    
La comprobación opcional en Chrome utiliza una base de datos de prueba independiente y requiere Playwright instalado en el entorno de desarrollo:

```powershell
.\.venv\Scripts\python.exe manage.py test core.browser_checks
```

Capturas del flujo actualizado: [Obra](docs/obra-desktop.png), [Espacio completo](docs/espacio-desktop.png), [Superficie](docs/superficie-desktop.png) y [Estimación múltiple](docs/estimacion-desktop.png).

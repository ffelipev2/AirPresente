# Diagnóstico y decisiones técnicas

## Inventario y privacidad

- **Identidad.** El inventario usa SetupAPI y la jerarquía Plug and Play para mostrar el nombre, el transporte y los identificadores que facilita Windows. El asistente compara dos inventarios y solo propone interfaces que aparecieron después de la referencia. Agrupa por el nodo físico o un contenedor específico si está disponible. Si falta una identidad de grupo, muestra las interfaces por separado. El VID y el PID sirven para revisar el resultado; distintos ejemplares de un producto pueden compartir ambos valores. [Identificadores USB](https://learn.microsoft.com/windows-hardware/drivers/install/standard-usb-identifiers) · [Contenedores de dispositivo](https://learn.microsoft.com/windows-hardware/drivers/install/devpkey-device-containerid)
- **Reconexión.** Se guardan el transporte, la identidad del grupo, los IDs derivados de las rutas de interfaz y sus metadatos HID. Al volver a detectar esas interfaces, la aplicación las selecciona automáticamente. Windows puede cambiar la identidad al cambiar de puerto, volver a emparejar o cambiar de transporte. En ese caso hay que repetir la identificación y volver a aprender los botones si cambia su ID.
- **Captura.** Windows registra Raw Input por uso HID. Para teclados, ratones y otras colecciones compartidas, el capturador lee primero la cabecera y consulta el identificador. Solo lee el cuerpo si la interfaz está seleccionada. El monitor comienza detenido. La tabla conserva hasta 600 filas en memoria y la aplicación guarda los controles identificados, los botones aprendidos y el perfil activo en `%LOCALAPPDATA%\G20InteractivePresenter\profiles.json`. Si el firmware o el controlador mezclan físicamente varias fuentes en una interfaz, Windows puede presentarlas como una sola y la aplicación no puede distinguirlas. [Raw Input](https://learn.microsoft.com/windows/win32/inputdev/about-raw-input)
- **Hotplug.** Las colecciones registradas generan notificaciones de cambio y un inventario periódico cada 1,5 s cubre los demás casos. La reconexión espera una identidad ya seleccionada. El estado indica presencia de la interfaz en Windows y un receptor puede permanecer presente cuando el mando no tiene enlace de radio. [Registro y notificaciones Raw Input](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-registerrawinputdevices)

## Eventos y métodos de captura

| Tipo | Código y estado |
| --- | --- |
| Teclado | `SC:flags:scan` o código virtual cuando falta el código físico. Muestra pulsación, liberación y repetición según la secuencia recibida. |
| Ratón | `BTN:n` para botones. La rueda entrega un delta con signo. El movimiento muestra muestras de coordenadas o distancias de la interfaz; no se usa para calibrar el giroscopio. |
| Uso HID | `Rid:página:uso` para controles digitales interpretados por el descriptor. La app compara informes del mismo ID para detectar pulsación y liberación. |
| Informe HID | Vista hexadecimal de un informe que no produjo un cambio digital interpretable. Se muestra de forma limitada y no es asignable. |

El modo HID directo abre en lectura las colecciones HID genéricas seleccionadas y recibe informes vía `ReadFile` asíncrono. Raw Input sigue atendiendo las interfaces de teclado y ratón seleccionadas. La vía directa puede fallar si el sistema reserva una colección, el controlador no concede acceso o la colección carece de informes de entrada. Algunos botones pueden llegar como comandos que Windows entrega sin identidad física, estar reservados al sistema o ser gestionados dentro del control. Por privacidad se omiten los comandos sin una interfaz atribuible. [Lectura de colecciones HID](https://learn.microsoft.com/windows-hardware/drivers/hid/opening-hid-collections) · [Interpretación de informes](https://learn.microsoft.com/windows-hardware/drivers/hid/interpreting-hid-reports) · [WM_APPCOMMAND](https://learn.microsoft.com/windows/win32/inputdev/wm-appcommand)

El monitor es observacional. No suprime eventos, no inyecta teclas y deja que Windows maneje el control con normalidad. Raw Input admite cambiar la entrega de ciertos mensajes heredados dentro de una aplicación, pero no ofrece bloqueo selectivo del dispositivo para las demás aplicaciones. Las duplicaciones entre colecciones independientes se muestran durante el diagnóstico, dado que aún no se conoce cómo reporta cada botón del G20S. El aprendizaje usa una pulsación inicial y un botón por función e interfaz. Las acciones, dobles pulsaciones y pulsaciones largas se implementarán junto al despacho de acciones. [Flags de RAWINPUTDEVICE](https://learn.microsoft.com/windows/win32/api/winuser/ns-winuser-rawinputdevice)

## Módulos

| Archivo | Responsabilidad |
| --- | --- |
| `main.py` | Arranque de Qt y ciclo de vida. |
| `presenter/win32.py` y `devices.py` | ABI de Windows, inventario y metadatos. |
| `presenter/capture.py` y `direct_hid.py` | Bucle Win32 en un hilo dedicado, captura por interfaz y entrega de eventos agrupados a Qt. |
| `presenter/events.py` | Normalización de estados y códigos de eventos. |
| `presenter/identification.py` y `wizard.py` | Comparación de inventarios, identidad persistente y flujo guiado de USB y Bluetooth. |
| `presenter/profiles.py` | Asignación y persistencia JSON mediante sustitución atómica del archivo. |
| `presenter/window.py` y `views.py` | Ventana, bandeja, esquema del control, monitor y prueba local. |

La interfaz usa la escala por pantalla de Qt 6. La evaluación de superposiciones en monitores mixtos corresponde a las fases de efectos visuales. [Qt y pantallas de alta resolución](https://doc.qt.io/qtforpython-6.12/overviews/qtdoc-highdpi.html)

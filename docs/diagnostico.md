# Diagnóstico y decisiones técnicas

## Inventario y privacidad

- **Identidad.** El inventario usa SetupAPI y la jerarquía Plug and Play para mostrar el nombre, el transporte y los identificadores que facilita Windows. El asistente compara dos inventarios y solo propone interfaces que aparecieron después de la referencia. Agrupa por el nodo físico o un contenedor específico si está disponible. Si falta una identidad de grupo, muestra las interfaces por separado. El VID y el PID sirven para revisar el resultado; distintos ejemplares de un producto pueden compartir ambos valores. [Identificadores USB](https://learn.microsoft.com/windows-hardware/drivers/install/standard-usb-identifiers) · [Contenedores de dispositivo](https://learn.microsoft.com/windows-hardware/drivers/install/devpkey-device-containerid)
- **Reconexión.** Se guardan el transporte, la identidad del grupo, los IDs derivados de las rutas de interfaz y sus metadatos HID. Al volver a detectar esas interfaces, la aplicación las selecciona automáticamente. Windows puede cambiar la identidad al cambiar de puerto, volver a emparejar o cambiar de transporte. En ese caso hay que repetir la identificación y volver a aprender los botones si cambia su ID.
- **Captura.** Windows registra Raw Input por uso HID. Para teclados, ratones y otras colecciones compartidas, el capturador lee primero la cabecera y consulta el identificador. Solo lee el cuerpo si la interfaz está seleccionada. El monitor comienza detenido por defecto. La tabla conserva hasta 600 filas en memoria y la aplicación guarda los controles identificados, los botones aprendidos y el perfil activo en `%LOCALAPPDATA%\G20InteractivePresenter\profiles.json`. Si el firmware o el controlador mezclan físicamente varias fuentes en una interfaz, Windows puede presentarlas como una sola y la aplicación no puede distinguirlas. [Raw Input](https://learn.microsoft.com/windows/win32/inputdev/about-raw-input)
- **Preferencias locales.** El mismo JSON guarda los ajustes de efectos, la lectura HID directa, el efecto elegido en la vista previa y si se habían activado las acciones del mando. En ese caso el monitor se reactiva al reconocer las interfaces confirmadas. Una sola instancia de AirPresente puede escribir la configuración a la vez. [Bloqueo de archivos en Qt](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QLockFile.html)
- **Hotplug.** Las colecciones registradas generan notificaciones de cambio y un inventario periódico cada 1,5 s cubre los demás casos. La reconexión espera una identidad ya seleccionada. El estado indica presencia de la interfaz en Windows y un receptor puede permanecer presente cuando el mando no tiene enlace de radio. [Registro y notificaciones Raw Input](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-registerrawinputdevices)

## Eventos y métodos de captura

| Tipo | Código y estado |
| --- | --- |
| Teclado | `SC:flags:scan` o código virtual cuando falta el código físico. Muestra pulsación, liberación y repetición según la secuencia recibida. |
| Ratón | `BTN:n` para botones. La rueda entrega un delta con signo. El movimiento muestra muestras de coordenadas o distancias de la interfaz; no se usa para calibrar el giroscopio. |
| Uso HID | `Rid:página:uso` para controles digitales interpretados por el descriptor. La app compara informes del mismo ID para detectar pulsación y liberación. |
| Informe HID | Vista hexadecimal de un informe que no produjo un cambio digital interpretable. Se muestra de forma limitada y no es asignable. |

El modo HID directo abre en lectura las colecciones HID genéricas seleccionadas y recibe informes vía `ReadFile` asíncrono. Raw Input sigue atendiendo las interfaces de teclado y ratón seleccionadas. La vía directa puede fallar si el sistema reserva una colección, el controlador no concede acceso o la colección carece de informes de entrada. Algunos botones pueden llegar como comandos que Windows entrega sin identidad física, estar reservados al sistema o ser gestionados dentro del control. Por privacidad se omiten los comandos sin una interfaz atribuible. [Lectura de colecciones HID](https://learn.microsoft.com/windows-hardware/drivers/hid/opening-hid-collections) · [Interpretación de informes](https://learn.microsoft.com/windows-hardware/drivers/hid/interpreting-hid-reports) · [WM_APPCOMMAND](https://learn.microsoft.com/windows/win32/inputdev/wm-appcommand)

El diagnóstico muestra todas las transiciones capturadas. **Activar acciones del mando** habilita el despacho de las asignaciones fuera del aprendizaje. Puedes asignar una pulsación simple, una doble dentro de 320 ms a partir de la primera liberación o una prolongada tras 600 ms. El gesto doble o prolongado consume la pulsación simple asociada. Si el firmware omite la liberación, algunos botones solo sirven para pulsación simple.

Para Spotlight, lupa y láser, el gesto **Mientras mantienes pulsado** muestra el efecto de inmediato y lo quita en la liberación de la misma interfaz y botón. Sustituye cualquier otro gesto asignado a ese botón en el perfil activo. Escape, detener la captura o desconectar la interfaz cancelan el efecto si falta la liberación.

Las teclas físicas siguen llegando a la aplicación en primer plano. Raw Input no ofrece supresión selectiva del dispositivo en las demás aplicaciones. La navegación reconoce códigos que ya corresponden a la dirección solicitada en el perfil de diapositivas y evita repetirlos. Con otras teclas originales, el programa de destino puede recibir ambas entradas. Windows puede impedir que un proceso normal envíe teclas a aplicaciones elevadas. [Flags de RAWINPUTDEVICE](https://learn.microsoft.com/windows/win32/api/winuser/ns-winuser-rawinputdevice) · [SendInput](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput)

## Superposiciones

- Una ventana Qt por pantalla sigue sus coordenadas lógicas y la escala de cada monitor. Las ventanas muestran contenido sin tomar el foco y permiten que los clics sigan llegando a la aplicación debajo. Las muestras de lupa usan coordenadas físicas. [DPI en Qt](https://doc.qt.io/qt-6/overviews/qtdoc-highdpi.html)
- La lupa muestrea una región pequeña con GDI. Windows 10 versión 2004 en adelante y Windows 11 pueden excluir las superposiciones de la captura para evitar el efecto de espejo. Si la exclusión no está disponible, la lupa amplía una instantánea que se renueva al activar el modo. La pantalla congelada conserva una muestra en memoria por monitor. El contenido protegido y algunas ventanas especiales pueden aparecer negros o quedar fuera de la muestra. [Exclusión de ventanas de captura](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-setwindowdisplayaffinity) · [BitBlt](https://learn.microsoft.com/windows/win32/api/wingdi/nf-wingdi-bitblt)
- Las anotaciones viven en la superposición. Al ocultar los efectos con Escape, el escritorio vuelve a verse en vivo. Para volver a mostrar trazos previos, activa **Dibujo**. **Borrar anotaciones** vacía el historial local.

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
| `presenter/overlay.py`, `effect_settings.py` y `presentation_view.py` | Ventanas por pantalla, efectos, dibujo, temporizador y vista previa. |
| `presenter/gestures.py` y `win_desktop.py` | Resolución de gestos, navegación Windows, captura y arranque opcional. |

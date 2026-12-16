# G20 Interactive Presenter

Aplicación de escritorio para Windows que comienza con el diagnóstico del G20S Pro BT. La primera fase permite identificar sus interfaces, observar los eventos que entrega Windows y aprender botones para un perfil. Las funciones de presentación y sus superposiciones corresponden a las fases siguientes.

## Ejecutar

El ejecutable compilado con PyInstaller funciona sin Python y sin conexión. Para trabajar desde el código fuente se recomienda Python 3.12 de 64 bits en Windows 10 (1809 o posterior) o Windows 11. Se usa la distribución Essentials de PySide6, que contiene Qt Widgets. [Plataformas de Qt para Windows](https://doc.qt.io/qt-6.12/windows.html)

```powershell
.\instalar.cmd
.\ejecutar.cmd
```

La instalación anterior descarga las dependencias. Si ya dispones de sus archivos `.whl` para el intérprete y la arquitectura de destino, usa `.\instalar.cmd C:\ruta\a\wheels` para instalar sin red. Ejecuta ambos comandos desde la carpeta del proyecto.

## Verificar el G20S Pro BT

1. Abre **Diagnóstico → Identificar control** y elige **Receptor USB** o **Bluetooth**. Deja conectados el teclado y el ratón habituales. Desconecta el receptor del mando para la prueba USB. Para Bluetooth, retira el receptor y apaga o desconecta el control en Windows.
2. Pulsa **Registrar inventario** con el mando desconectado. Cuando el asistente te lo indique, conecta el receptor o enciende y conecta el control por Bluetooth. Si es el primer emparejamiento, usa **Configuración → Bluetooth y dispositivos → Agregar dispositivo**.
3. El asistente muestra las interfaces nuevas del transporte elegido, junto con VID, PID, ID, Usage Page y Usage. Si aparece un solo grupo, se preselecciona. Si aparecen varios, elige el del control. Pulsa **Guardar e iniciar monitor**. También puedes seguir usando el inventario manual y **Ver interfaz**.
4. Presiona y suelta por separado direcciones, OK, botones multimedia y de volumen, teclado numérico y teclas adicionales. Mantén cada botón pulsado como prueba aparte. Mueve el Air Mouse y comprueba el movimiento, botones y rueda si corresponde. Anota el transporte, ID, código y secuencia de estados de cada botón.
5. Mientras el monitor está activo, prueba el teclado y ratón habituales. Sus eventos deben quedar fuera de la tabla siempre que el controlador los exponga mediante interfaces distintas y estén sin marcar.
6. Si faltan botones, comprueba primero que estén marcadas todas las colecciones del mando. Activa **Probar lectura HID directa** y repite la prueba con las colecciones HID genéricas o multimedia. Los informes sin interpretación aparecen en hexadecimal. Documenta los botones que sigan sin producir eventos.
7. Para guardar un botón, elige una función, pulsa **Aprender botón** y presiona el botón físico dentro de 15 segundos. Consulta la asignación en **Perfiles**. Cada transporte puede generar un ID y código diferentes. Las asignaciones guardadas quedan disponibles para las fases siguientes.
8. Desconecta y reconecta el control. La aplicación vuelve a marcar las interfaces guardadas cuando Windows devuelve la misma identidad. El monitor sigue activo si ya estaba en marcha. Si la aplicación acaba de iniciarse, pulsa **Iniciar monitor** para capturar eventos.

Si Windows conserva las interfaces Bluetooth al apagar el mando, puedes quitar el emparejamiento antes de registrar el inventario y volver a emparejarlo después. Un cambio de puerto USB o un nuevo emparejamiento a veces genera otra identidad. Usa el asistente de nuevo en ese caso. El receptor USB puede seguir apareciendo conectado al apagar el control. Retíralo físicamente para comprobar la desaparición de sus interfaces.

**Prueba sin control:** haz clic en el área local de **Inicio** y prueba pulsación, liberación, repetición, movimiento y rueda. El área responde dentro de la ventana y mantiene una indicación momentánea. Para detener el monitor Raw Input pulsa **Escape** con la aplicación en primer plano, usa el botón del monitor o el menú de la bandeja. Si está disponible la bandeja, cerrar la ventana la oculta y **Salir** termina el proceso.

## Pruebas y compilación

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\ejecutar.cmd --smoke-test
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm G20InteractivePresenter.spec
```

PyInstaller genera `dist\G20InteractivePresenter.exe`. La prueba de arranque comprueba la inicialización de Qt y la respuesta del inventario nativo. Las pruebas unitarias cubren transiciones de eventos, conflictos de asignación y persistencia JSON. Los códigos, tiempos y botones del G20S Pro BT se verifican con los pasos anteriores para ambos transportes.

Consulta [decisiones técnicas y limitaciones](docs/diagnostico.md) para interpretar los resultados y conocer la estructura del código.

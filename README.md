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

1. Abre **Diagnóstico** con el control desconectado. Pulsa **Actualizar** y observa el inventario base.
2. Prueba un transporte cada vez. En USB, apaga o desconecta la sesión Bluetooth e inserta el receptor de 2,4 GHz. En Bluetooth, retira el receptor, pon el control en modo de emparejamiento según su manual y usa **Configuración → Bluetooth y dispositivos → Agregar dispositivo**.
3. Marca solamente las interfaces nuevas que correspondan al mando. Un mismo control puede aparecer como teclado, ratón y control multimedia. La columna **Grupo / colección** y **Ver interfaz** ayudan a comparar las interfaces. Si dudas, desconecta el dispositivo y comprueba cuáles desaparecen.
4. Pulsa **Iniciar monitor**. Presiona y suelta por separado direcciones, OK, botones multimedia y de volumen, teclado numérico y teclas adicionales. Mantén cada botón pulsado como prueba separada. Mueve el Air Mouse y comprueba el movimiento, botones y rueda si corresponde. Anota para cada botón el transporte, ID, código y secuencia de estados observada.
5. Mientras el monitor está activo, prueba el teclado y ratón habituales. Sus eventos deben quedar fuera de la tabla siempre que el controlador los exponga mediante interfaces distintas y estén sin marcar.
6. Si faltan botones, comprueba primero que estén marcadas todas las colecciones del mando. Activa **Probar lectura HID directa** y repite la prueba con las colecciones HID genéricas o multimedia. Los informes sin interpretación aparecen en hexadecimal. Documenta los botones que sigan sin producir eventos.
7. Para guardar un botón, elige una función, pulsa **Aprender botón** y presiona el botón físico dentro de 15 segundos. Consulta la asignación en **Perfiles**. Cada transporte puede generar un ID y código diferentes. Las asignaciones guardadas quedan disponibles para las fases siguientes.
8. Desconecta y reconecta el control. La app recupera una selección cuando vuelve la misma ruta de interfaz. El receptor USB puede seguir apareciendo conectado aunque apagues el control. Para probar la desaparición del receptor, retíralo físicamente.

**Prueba sin control:** haz clic en el área local de **Inicio** y prueba pulsación, liberación, repetición, movimiento y rueda. El área responde dentro de la ventana y mantiene una indicación momentánea. Para detener el monitor Raw Input pulsa **Escape** con la aplicación en primer plano, usa el botón del monitor o el menú de la bandeja. Si está disponible la bandeja, cerrar la ventana la oculta y **Salir** termina el proceso.

## Pruebas y compilación

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\ejecutar.cmd --smoke-test
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm G20InteractivePresenter.spec
```

PyInstaller genera `dist\G20InteractivePresenter.exe`. La prueba de arranque comprueba la inicialización de Qt y la respuesta del inventario nativo. Las pruebas unitarias cubren transiciones de eventos, conflictos de asignación y persistencia JSON. Los códigos, tiempos y botones del G20S Pro BT se verifican con los pasos anteriores para ambos transportes.

Consulta [decisiones técnicas y limitaciones](docs/diagnostico.md) para interpretar los resultados y conocer la estructura del código.

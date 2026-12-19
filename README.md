# Vostighard

Gestor y reproductor de música para escritorio (Linux), pensado para bibliotecas grandes ordenadas en carpetas y para escuchar con la mejor calidad posible.

- **Colecciones** al estilo Steam: juntá artistas, discos o temas sueltos en colecciones propias, y excluí los discos o temas que no quieras dentro de un artista.
- **Aleatorio con decaimiento**: cada tema que suena pierde probabilidad de volver a salir, y la recupera de a poco. Así una colección grande no repite siempre lo mismo.
- **Calidad**: reproduce con mpv, sin cortes entre temas (*gapless*), con modo **Bit-perfect** y un indicador del formato real que llega a la placa de sonido.
- **Cola** de reproducción con historial, "Reproducir a continuación" y "Agregar a la cola".
- **Teclas multimedia** del teclado y control desde el escritorio (MPRIS en Linux; en Windows, el panel de medios que aparece junto al volumen).
- Búsqueda, estadísticas de escucha, ecualizador opcional y copias de seguridad automáticas.

## Instalación

### Opción 1: paquete para Ubuntu 24.10 o más nuevo

Necesita una versión de Ubuntu que traiga PySide6 (la parte de Qt para Python), que Ubuntu incluye desde la 24.10. **En Ubuntu 24.04 no se puede instalar: usá la opción 2.**

Descargá `vostighard_<versión>_all.deb` desde la sección **Releases** del repositorio e instalalo con:

```bash
sudo apt install ./vostighard_0.5.0_all.deb
```

`apt` instala también lo que haga falta (Python, Qt y mpv de Ubuntu). Después, Vostighard aparece en el menú de aplicaciones, o se abre con el comando `vostighard`. Para desinstalarlo: `sudo apt remove vostighard` (tu biblioteca, colecciones y configuración no se borran).

Probado en Ubuntu 26.04. Para saber qué versión tenés: `lsb_release -d`.

### Opción 2: desde el código (cualquier Linux, incluido Ubuntu 24.04)

Requisitos: Linux con escritorio, Python 3.11 o más nuevo, y:

```bash
sudo apt install libmpv2 python3-venv git
```

1. Descargá el proyecto y entrá a la carpeta:

```bash
git clone https://github.com/FacundoIFleitas/Vostighard.git
```
```bash
cd Vostighard
```

2. Creá un entorno virtual de Python (una carpeta `.venv` con las dependencias del proyecto, separadas del resto del sistema) e instalá las dependencias. Todos los comandos que empiezan con `.venv/bin/python` se ejecutan **parado en esta carpeta** (`cd Vostighard`); desde otra, la terminal dice que `.venv/bin/python` no existe.

```bash
python3 -m venv .venv
```
```bash
.venv/bin/pip install -r requirements.txt
```

3. Abrí la app:

```bash
.venv/bin/python main.py
```

4. (Opcional) Agregala al menú de aplicaciones, para abrirla como cualquier otro programa y que el escritorio la muestre en los controles multimedia:

```bash
.venv/bin/python -m tools.install_desktop
```

## Primer uso: la carpeta de música

La primera vez se abre **Configuración** para que elijas tu carpeta de música; después, Vostighard la lee entera. Espera esta forma:

```
Música/
├── Almendra/                      ← cada carpeta es un artista
│   ├── folder.jpg                 ← imagen del artista (opcional)
│   ├── [1969] Almendra/           ← cada subcarpeta es un álbum
│   │   ├── cover.jpg
│   │   ├── 01 - Muchacha.flac
│   │   └── ...
│   └── [1970] Almendra II/
│       ├── CD 1/                  ← las subcarpetas del álbum (CD 1, CD 2...) son parte del mismo álbum
│       └── CD 2/
└── Pescado Rabioso/
    └── ...
```

- El año del álbum se toma del nombre de la carpeta: `[1970] Título`, `(1970) Título` o `1970 - Título`.
- El título de cada tema sale de sus etiquetas; si no tiene, del nombre del archivo.
- **Imagen del artista**: `folder.jpg` (o `.png`, `.jpeg`, `.webp`) en la carpeta del artista; si no hay, la portada de su primer disco. **Portada del álbum**: una imagen en la carpeta del disco o, si no hay, la que viene dentro de los archivos.
- Formatos de audio: FLAC, MP3, OGG, Opus, M4A, WAV, APE y WavPack.
- Los temas sueltos directamente en la carpeta del artista se agrupan en un álbum "(sueltos)".
- Cada carpeta es un artista distinto: "Pappo" y "Pappo's Blues" se muestran por separado, y nunca se mezclan.

Cuando agregues, cambies o borres música, tocá **Actualizar biblioteca** (abajo a la izquierda), o activá en Configuración "Buscar cambios en la carpeta al abrir la app". Solo se vuelven a leer los archivos que cambiaron. Si renombrás o movés un disco, conserva sus colecciones y estadísticas. Si te olvidás y ponés a sonar algo cuyo archivo ya no está, la app te avisa y te ofrece actualizarla.

## Cómo se usa

**Biblioteca.** Artistas → discos → temas. Doble clic para entrar o reproducir; los nombres de artista y álbum en naranja claro son enlaces. Clic derecho en cualquier lugar para reproducir, encolar o agregar a una colección.

**Carpetas de artistas.** Para ordenar una biblioteca grande, arrastrá un artista sobre otro: se ilumina el de abajo y, al soltar, se crea una carpeta con los dos (te pide un nombre). Arrastrando más artistas sobre la carpeta, se suman. También desde el clic derecho de un artista (o de varios seleccionados): "Mover a carpeta" y "Sacar de la carpeta". Ordenando por nombre, las carpetas aparecen primero y después los artistas sueltos. Cada carpeta muestra las imágenes de sus primeros artistas; doble clic la abre, y clic derecho permite reproducirla, agregarla a una colección, renombrarla o deshacerla. Es solo una forma de ordenar: no es una colección, no toca tus archivos y los artistas siguen siendo distintos.

**Moverse por una biblioteca grande.**
- **Letras A–Z** a la derecha de la Biblioteca y de cada carpeta: un clic salta a esa letra (▲ vuelve arriba, a las carpetas). Si arrastrás un artista y pasás por encima de una letra, la grilla salta ahí. Y arrastrando cerca del borde de arriba o de abajo, la grilla se desplaza sola, más rápido cuanto más cerca del borde.
- **Orden**, en el desplegable del encabezado: por nombre, **agregados hace poco** (los artistas con discos nuevos primero; un disco que movés o renombrás conserva su fecha) o **más escuchados**. En los dos últimos, las carpetas se mezclan con los artistas.
- **Tamaño de las portadas**: Ctrl + ruedita del mouse sobre cualquier grilla las agranda o achica; se recuerda al cerrar.

**Colecciones.** Creá una con **Nueva colección** y llenala arrastrando artistas, discos o temas sobre ella en el panel izquierdo (la colección se ilumina antes de soltar; soltando en el espacio libre de abajo se crea una nueva), o desde el clic derecho. Si parte de lo que agregás ya está (por ejemplo, agregás un artista y uno de sus discos ya estaba), o la colección ya tiene un tema con el mismo nombre del mismo artista (la versión de estudio y la en vivo), pregunta si agregar todo o omitir lo que ya está. Nada suena dos veces. Se muestran como árbol desplegable. Con clic derecho → "Quitar de la colección" se quita todo lo seleccionado (también discos o temas puntuales dentro de un artista). Lo quitado deja de sonar enseguida, queda en gris 20 segundos por si te arrepentís (clic derecho → "Volver a incluir") y después desaparece. Los discos y temas excluidos dentro de un artista se pueden ver con el botón **Ver excluidos**, para volver a incluirlos. Doble clic en una colección del panel la reproduce.

**Modos** (selector de la barra inferior):
- **Decaimiento**: aleatorio, pero cada tema escuchado baja su probabilidad a la mitad y los demás la recuperan de a poco. Ningún tema queda nunca en cero. Cada colección guarda sus propias probabilidades.
- **Aleatorio**: todos con la misma probabilidad.
- **Secuencial**: en orden.

Un tema cuenta como **escuchado** si sonó 30 segundos, o la mitad si es más corto.

**Cola.** El botón **Cola** muestra el historial, lo que suena y lo que viene. Lo que agregues con "Reproducir a continuación" o "Agregar a la cola" tiene prioridad sobre el modo, y se puede reordenar arrastrándolo dentro de la cola.

**Búsqueda.** **Ctrl+F**. Busca en artistas, discos y temas sin importar mayúsculas ni acentos ("charly garcia" encuentra "García"), y cada palabra puede estar en cualquiera de ellos.

**Más escuchados.** En el panel izquierdo; la columna **Escuchas** de cada disco muestra cuántas veces sonó cada tema (pasando el mouse, cuándo fue la última).

**Atrás y adelante.** Los botones laterales del mouse (o Alt+← y Alt+→) recorren las páginas que visitaste, como en un navegador: artistas, discos, colecciones, búsquedas y Más escuchados.

**Al cerrar** se recuerdan el modo, la colección abierta y el tema que sonaba: al abrir queda cargado en pausa, en el mismo segundo. También al apagar la PC o cerrar la sesión con la app abierta.

### Atajos

| Tecla | Acción |
|---|---|
| Espacio | Reproducir / pausa |
| Ctrl+F | Buscar |
| Esc | Limpiar la búsqueda |
| Ctrl+, | Configuración |
| Botones laterales del mouse, Alt+← / Alt+→ | Página anterior / siguiente |
| Teclas multimedia | Reproducir, pausa, anterior, siguiente |

## En el celular

Hay una app de Android, en la carpeta `android/`, para escuchar la música de la PC desde el celular en cualquier lugar con internet. La PC se publica con [Tailscale](https://tailscale.com), que le da una dirección fija con HTTPS sin tocar el router. Hay dos formas de conexión, y se cambia cuando quieras en **Configuración → Celulares**:

- **Fácil** (la de entrada): el celular solo necesita la app y escanear el código. La dirección queda en internet, pero nadie entra sin el código de un celular vinculado (una clave imposible de adivinar; además, quien pruebe claves al azar queda frenado un rato).
- **Privada**: el servidor solo se ve dentro de tu red de Tailscale. Cada celular necesita Tailscale, con tu cuenta o con la PC compartida desde la consola de Tailscale (Machines → ⋯ → Share). Es la más segura.

Pasos:

1. Instalá Tailscale en la PC (`sudo tailscale up`) y activá en su consola **MagicDNS** y **HTTPS Certificates**.
2. En la PC, este comando deja el servidor andando y publicado. Depende de cómo instalaste Vostighard:
   - **Con el paquete `.deb`:**
     ```bash
     cd /usr/share/vostighard && python3 -m tools.install_server
     ```
   - **Desde el código:** parado en la carpeta del proyecto (la que creó `git clone`):
     ```bash
     cd Vostighard && .venv/bin/python -m tools.install_server
     ```
   La primera vez, Tailscale muestra un enlace para permitir la conexión fácil (Funnel): abrilo, aceptá, y el comando termina solo. Para la conexión privada desde el principio, agregá `--private`. Si al final avisa que falló Tailscale, corré `sudo tailscale set --operator=$USER` y repetí el comando.
3. Instalá la app en el celular: el APK está en la página de [Releases](https://github.com/FacundoIFleitas/Vostighard/releases) (Android pide permitir instalar apps de esa fuente).
4. En Vostighard, **Configuración → Celulares → Vincular un celular** pide un nombre y muestra un código QR: escanealo desde la app. Si el celular está en otra casa, mandale una foto del código y que la escanee desde otra pantalla; ya vinculado, borrá el mensaje. En esa misma ventana ves los celulares vinculados y los desvinculás. (Desde la terminal, en la misma carpeta y con el mismo Python del paso 2: `-m server pair "Celular"`, `-m server devices` y `-m server revoke N`.)

**Invitados.** Al vincular, la casilla **Invitado: solo escucha** viene marcada: es para el celular de otra persona. Un invitado escucha toda la biblioteca y las colecciones, pero no suma a tus "Escuchas", no cambia el aleatorio de tus colecciones, no las edita y no maneja la PC. Para tus propios celulares, destildala (o después, en la lista: **Hacer propio**).

En el celular están la biblioteca (con tus carpetas) y las colecciones, con los mismos tres modos. El orden lo decide la PC, así que el decaimiento funciona igual que en la computadora: lo que escuchás en el celular cuenta en "Escuchas" y baja la probabilidad del tema en esa colección. Manteniendo apretado un tema: "Reproducir a continuación" o "Agregar a la cola". La lupa de la biblioteca busca artistas, discos y temas. Las colecciones también se arman desde el celular: el botón **A una colección** de un disco o un artista, o manteniendo apretado un tema → "Agregar a una colección…", que permite elegir una o crear una nueva; si algo ya estaba, pregunta lo mismo que la PC (agregar todo u omitir lo que ya está). Dentro de una colección, tocando un artista o un disco se abre como en el árbol de la PC, y manteniendo apretado un artista, disco o tema se quita; así se puede sacar un solo disco (o tema) de un artista entero. Lo que quitaste de adentro queda en gris, y manteniéndolo apretado se vuelve a incluir. La PC muestra el cambio al instante. En Colecciones está también **Más escuchados**: los 100 temas que más sonaron, con sus escuchas, para reproducirlos en cualquier modo. Desde la pantalla de lo que suena, el ícono de la cola muestra lo que viene: tocando un tema salta a él, y manteniendo apretado uno de la cola se quita. Al abrir la app queda cargado, en pausa y en el mismo segundo, lo último que sonaba.

En el menú ⋮ de la biblioteca está también **Suavizar al pausar y reanudar** (activado de entrada), como en la PC. La normalización de volumen se elige en ese mismo menú (apagada, por tema o por álbum) y usa las mediciones de la PC: con un celular vinculado, la PC mide la biblioteca en segundo plano aunque allá la normalización esté apagada.

### El celular como control remoto de la PC

El botón del monitor (arriba, en la Biblioteca, las Colecciones y la pantalla de lo que suena) elige **dónde suena**: en el celular o en la PC. Con **La PC** elegida, el celular es un control remoto del Vostighard de la computadora: lo que reproducís, la cola, los modos, adelantar y pasar de tema actúan allá, y la pantalla de lo que suena muestra lo de la PC. También la manejan la notificación, la pantalla bloqueada y los botones de volumen del celular.

- **Volumen**: con Bit-perfect activado en la PC, el celular mueve el volumen del sistema (en una placa USB, el de la placa) y la señal sigue sin tocar; con Bit-perfect apagado, mueve el volumen de la app. Bit-perfect se prende y se apaga desde el celular.
- **Si Vostighard está cerrado en la PC**, el celular lo abre (hace falta tener la sesión iniciada en la PC; con la pantalla bloqueada también funciona).
- **Pasar la música de un lado al otro**: en esa misma ventana, "Pasar lo que suena a la PC" o "a este celular" se lleva lo que está sonando (los mismos temas, el modo, la cola, el tema y el segundo) y lo pausa donde estaba.

La conexión entre el servidor y la app de la PC es un canal local, privado de tu usuario en esa computadora: no abre nada nuevo en la red.

### Publicar la app

El APK de Releases va firmado con una clave tuya, que vive fuera del proyecto. Se crea una sola vez:

```bash
mkdir -p ~/.config/vostighard && ~/android-studio/jbr/bin/keytool -genkeypair -v -keystore ~/.config/vostighard/vostighard-release.jks -alias vostighard -keyalg RSA -keysize 4096 -validity 10000
```

y después se anota en `~/.config/vostighard/signing.properties` (con `chmod 600`):

```
storeFile=/home/<usuario>/.config/vostighard/vostighard-release.jks
storePassword=<la contraseña>
keyAlias=vostighard
keyPassword=<la contraseña>
```

Guardá una copia de la clave y de la contraseña en otro lado: una actualización firmada con otra clave no se instala encima de la app vieja. Con eso, `.venv/bin/python -m tools.build_apk` deja `dist/vostighard-android-<versión>.apk`, listo para subir a Releases.

## Jam: escuchar con amigos

El botón **Jam** de la barra de abajo arma una sesión para escuchar con otros lo que suena en tu PC, todos en el mismo segundo. **Empezar una jam** muestra un link y un código QR: quien lo abre pone su nombre y entra desde el navegador (Chrome en la PC o en Android), sin instalar nada. Escuchan el archivo original, sin recomprimir. No hay botón de descarga.

- **Agregar temas**: los invitados buscan en tu biblioteca y agregan a la cola de Vostighard (hasta 20 cada uno a la vez). En la cola se ve quién agregó cada tema, y cada uno puede sacar los suyos. Si ponés otro disco, esos temas siguen en la cola.
- **En la misma casa**, que suene solo la PC: los demás eligen **Entrar sin sonido** y usan el celular para agregar temas.
- **Permisos**: en la ventana de la jam ves quiénes están, y podés sacar a alguien (también se van de la cola los temas que agregó), dejar que los invitados pausen y cambien de tema, o cerrar la entrada a gente nueva. Quien sacaste puede volver a entrar con el mismo link si no cerrás la entrada.
- **El link deja de servir** cuando terminás la jam o cerrás Vostighard. Mientras dura, entra cualquiera que lo tenga.

**Entrar desde otro Vostighard.** Si tu amigo también tiene Vostighard, en **Jam → Entrar a la jam de un amigo** pega el link y pone su nombre: suena el archivo original por su propio reproductor, con su volumen, ecualizador y Bit-perfect. No necesita el servidor ni Tailscale. Desde esa ventana busca en la biblioteca del dueño, ve la cola y, si está permitido, pausa y cambia de tema para todos. El botón de pausa de la barra lo silencia solo a él. Lo que estaba escuchando vuelve, en pausa, al salir; si pone música propia, sale de la jam.

**Sumar temas de otra biblioteca.** Con el permiso **Los invitados pueden sumar temas de su biblioteca** (apagado al empezar), quien entró desde Vostighard agrega temas suyos con clic derecho → **Agregar a la cola**, como siempre. El archivo se manda entero y sin tocar a la PC del dueño, y suena cuando le toca. Queda en una carpeta temporal, no entra en la biblioteca ni en las escuchas, y se borra al terminar la jam. Activalo solo con gente de confianza: estás recibiendo archivos de otras personas.

Hace falta el servidor, igual que para el celular, con la conexión **Fácil**; con la Privada, el link solo abre en dispositivos de tu red de Tailscale. Cada persona que escucha usa subida de tu internet, aproximadamente 1 Mbps con un FLAC común. Al adelantar un tema, los invitados tardan unos 2 segundos en acomodarse, y los parlantes Bluetooth agregan su propia demora.

## Calidad de sonido

- **Gapless**: los discos en vivo o conceptuales suenan sin cortes entre temas.
- Vostighard **no remuestrea**: cada tema sale con su frecuencia original (44,1 kHz, 48 kHz...).
- **Bit-perfect** (botón en la barra): deja fijo el volumen de la app en 100, para que la señal llegue sin modificar a la placa. El volumen se maneja desde el sistema o los auriculares.
  En Windows además usa el **modo exclusivo** de la placa: Windows no mezcla ni remuestrea, pero mientras suena Vostighard las otras aplicaciones no se escuchan.
- **Suavizar al pausar y reanudar** (Configuración, activado de entrada): al pausar el volumen baja en 0,3 segundos, y al reanudar sube en medio segundo, así el sonido no entra de golpe. También con Bit-perfect: solo cambia ese momento; en cuanto termina la subida, la señal vuelve a llegar intacta. No afecta el paso de un tema a otro (el gapless sigue igual).
- **Indicador de formato** (debajo del título): muestra el formato del archivo y, si el sistema lo está convirtiendo a otra frecuencia antes de la placa, lo avisa.
- **Ecualizador** (botón **EQ**): 10 bandas con ajustes predefinidos. Viene apagado: ecualizar modifica la señal, así que Bit-perfect lo pone en pausa. Para no saturar, baja el volumen general tanto como la banda más subida.
- **Normalización de volumen** (Configuración): iguala el volumen entre temas (**Por tema**) o entre discos respetando las diferencias dentro de cada uno (**Por álbum**). La primera vez mide toda la biblioteca en segundo plano, con el estándar EBU R128 (unos minutos cada mil temas); después, solo lo nuevo. Nunca sube un tema más de lo que permite su pico, así que no satura. Como modifica la señal, Bit-perfect la pone en pausa. El ajuste aplicado se ve en el indicador de formato (por ejemplo "−6,2 dB").

### Si el indicador avisa que el sistema convierte la frecuencia

Muchas instalaciones de Ubuntu fijan PipeWire en 48 kHz y convierten todo lo demás (los CD son 44,1 kHz). Para que PipeWire use la frecuencia de cada tema, creá el archivo `~/.config/pipewire/pipewire.conf.d/10-frecuencias.conf` con:

```
context.properties = {
    default.clock.allowed-rates = [ 44100 48000 88200 96000 ]
}
```

Poné solo las frecuencias que tu placa soporte (en placas USB las ves con `cat /proc/asound/card*/stream*`) y reiniciá el audio:

```bash
systemctl --user restart pipewire pipewire-pulse wireplumber
```

## Copias de seguridad

Al abrir y cerrar la app (y antes de cada actualización de la biblioteca) se guarda una copia de la base de datos en `~/.local/share/vostighard/backups`; se conservan las 10 últimas. Ahí también se guarda `colecciones.json`, con tus colecciones, exclusiones y probabilidades descritas por ruta de archivo, que sirve aunque haya que rehacer la base desde cero.

Con la app cerrada:

```bash
.venv/bin/python -m tools.restore_backup
```

lista las copias, y `.venv/bin/python -m tools.restore_backup 3` restaura la número 3 (antes guarda la base actual, por las dudas).

## Herramientas

Se ejecutan desde la carpeta del proyecto con `.venv/bin/python -m tools.<nombre>` (con el paquete `.deb`: desde `/usr/share/vostighard` con `python3 -m tools.<nombre>`; `install_desktop`, `build_apk` y `build_deb` sirven solo instalando desde el código):

| Herramienta | Para qué sirve |
|---|---|
| `install_desktop` | Agrega Vostighard al menú de aplicaciones (instalación desde el código) |
| `install_server [--private]` | Deja corriendo el servidor para el celular y lo publica con Tailscale (por internet, o solo en tu red con `--private`) |
| `build_apk` | Arma el APK firmado de la app del celular en la carpeta `dist/` |
| `build_deb` | Arma el paquete `.deb` en la carpeta `dist/` |
| `restore_backup [n]` | Lista o restaura copias de seguridad |
| `export_collections [archivo.json]` | Exporta las colecciones a JSON |
| `import_collections archivo.json` | Recrea colecciones desde un JSON exportado |
| `audio_check "tema.flac"` | Compara el formato del archivo con el que llega a la placa |
| `check_covers` | Dice de dónde sale la imagen de cada artista |

También se puede sincronizar la biblioteca sin abrir la app: `.venv/bin/python import_library.py [carpeta]`.

## Dónde guarda las cosas

| Qué | Dónde |
|---|---|
| Base de datos | `~/.local/share/vostighard/vostighard.db` (con sus archivos `-wal` y `-shm` al lado; para copiarla a mano, cerrá antes la app) |
| Configuración | `~/.config/Vostighard/Vostighard.conf` |
| Copias de seguridad | `~/.local/share/vostighard/backups` |
| Miniaturas de portadas | `~/.cache/vostighard/covers` (se pueden borrar desde Configuración) |

## Para desarrollar

```bash
.venv/bin/python -m pytest
```

Las pruebas usan una base temporal y audio generado; no tocan tu biblioteca ni tu configuración, y no hacen sonar nada.

```
core/     biblioteca: escaneo, importación, base SQLite, colecciones, modos, búsqueda, estadísticas
player/   reproducción: mpv, orden de reproducción y cola, ecualizador, formato de salida, MPRIS
ui/       interfaz en PySide6
tools/    herramientas de línea de comandos
tests/    pruebas (pytest)
```

### En Windows

**Con el instalador:** bajá `vostighard-setup-<versión>.exe` y abrilo. Se instala solo para tu usuario (no pide permiso de administrador) y deja Vostighard en el menú Inicio; si querés, también un acceso en el escritorio y el servidor para el celular arrancando con Windows. Como todavía no está firmado, Windows avisa que es de un editor desconocido: **Más información → Ejecutar de todas formas**. Para quitarlo: **Configuración → Aplicaciones → Vostighard → Desinstalar**; tu base, colecciones y configuración quedan en `%LOCALAPPDATA%\Vostighard` por si lo volvés a instalar.

Para usar el celular, instalá también [Tailscale para Windows](https://tailscale.com/download) e iniciá sesión. Después, en **Configuración → Celulares**: si el servidor no está andando, el botón **Iniciar el servidor** lo prende (y queda para cada inicio de Windows); ahí mismo elegís la conexión y vinculás el celular.

GitHub arma el instalador en cada cambio de `master`: en la pestaña **Actions**, **Programa de Windows**, el archivo `vostighard-setup`.

Las teclas de medios y el panel de medios de Windows (**Windows + A**) necesitan las piezas multimedia de Windows. Las ediciones **N** no las traen: se instalan gratis desde **Configuración → Aplicaciones → Características opcionales → Media Feature Pack**. Sin ellas Vostighard suena igual, solo que sin ese panel.

**Desde el código** (para programar):

1. Instalá [Python 3.14](https://www.python.org/downloads/) (tildando *Add python.exe to PATH*) y [Git for Windows](https://git-scm.com/download/win).
2. En PowerShell:

   ```powershell
   git clone https://github.com/FacundoIFleitas/Vostighard.git
   cd Vostighard
   py -3.14 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. Bajá el archivo `mpv-dev-x86_64-<fecha>-git-….7z` de [mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake/releases) y copiá `libmpv-2.dll` a una carpeta `mpv` dentro de `Vostighard`.
4. Abrí la app con `.venv\Scripts\python main.py`.
5. Para que el servidor del celular arranque solo al iniciar sesión: `.venv\Scripts\python -m tools.install_server` (con Tailscale para Windows instalado y conectado).

Para armar el instalador vos mismo: `pip install pyinstaller`, [Inno Setup 6](https://jrsoftware.org/isinfo.php) y `python -m tools.build_windows` (deja todo en `dist`).

## Licencia

MIT: podés usar, copiar, modificar y distribuir Vostighard libremente, manteniendo el aviso de copyright. Ver [LICENSE](LICENSE).

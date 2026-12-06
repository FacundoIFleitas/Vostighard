# Vostighard

Gestor y reproductor de música de escritorio, para Ubuntu, en Python 3.14 con PySide6.
Las instrucciones y las respuestas son en español.
El código (nombres de funciones, variables, archivos, columnas de la base) va en inglés, con comentarios en inglés y solo cuando son realmente necesarios. Los textos que ve el usuario en la interfaz siguen en español.

## Qué hace
- Escanea la carpeta de música elegida en Configuración (QSettings `music_root`; si falta, se deduce de la base) y guarda artistas, álbumes y temas en SQLite.
- Colecciones estilo Steam (artistas, álbumes o temas sueltos), que se muestran como árbol desplegable.
- Reproduce con mpv (python-mpv), buscando la máxima calidad (FLAC, sin remuestreo desde el programa).
- Tres modos: secuencial, aleatorio puro y aleatorio con decaimiento (cada tema que suena baja su peso a la mitad; hay piso mínimo y recuperación gradual de los demás). Los pesos se guardan por colección en la tabla `track_weights`. Un tema cuenta como escuchado si sonó 30 s o la mitad de su duración.
- Cola explícita ("Reproducir a continuación", "Agregar a la cola") con prioridad sobre el modo.
- Teclas de medios globales por MPRIS (dbus-next).

## Reglas importantes
- Estructura de la biblioteca: la carpeta de primer nivel es el artista; cada carpeta hija es un álbum; el audio de subcarpetas (CD1, Capítulo I...) pertenece a ese álbum. La app debe ser genérica y no depender de cómo se llamen los discos.
- Los artistas NUNCA se fusionan: Pappo y Pappo's Blues, los tres Spinetta, los dos Billy Bond, etc. son artistas distintos. No agregar ninguna función de fusión.
- Imagen de artista: `folder.*` (jpg, png, jpeg, webp) en la carpeta del artista. Respaldo: portada del primer álbum, y después la incrustada.
- Las portadas se muestran completas, sin recortar (bandas oscuras si hace falta).
- Estilo visual: oscuro con naranja apagado (`#D9822B` sobre `#16161A`), nada fluorescente.

## Estructura
- `core/`: scanner.py, importer.py (sync: adds, re-reads by mtime, deletes missing, carries collections/weights/plays over to moved items with the same names; guess_root), search.py (accent/case-insensitive), stats.py (play_stats), loudness.py (EBU R128 per track, track/album gain), database.py (SQLite, automatic migration), collection.py, folders.py (artist folders: library tidying only, one folder per artist, empty ones deleted), modes.py, weights.py, covers.py
- `player/`: audio_output.py (real device rate from /proc/asound, file format), play_order.py (PlayOrder: history, queue, mode; no audio, fully tested), engine.py (mpv + gapless preload + weights + plays), equalizer.py (10 bands -> mpv af lavfi graph, presets), analyzer.py (LoudnessAnalyzer: silent mpv instances measuring loudness), mpris.py (media keys)
- `ui/`: window.py (main window: panel, grids, table, tree), history.py (back/forward; mouse side buttons via an app event filter, Alt+arrows), player_bar.py (PlayerBarMixin), queue_panel.py (QueuePanelMixin), cover_loader.py (thumbnails cached in ~/.cache/vostighard/covers, keyed by folder mtime), library_sync.py (sync on a QThread), settings_dialog.py, equalizer_dialog.py, widgets.py (drag views, PageHeader, fade), icons.py (QPainter icons), style.py
- `tools/`: run with `python -m tools.<name>` (audio_check, check_covers, install_desktop, build_deb, restore_backup, export/import_collections)
- `assets/`: app icon
- `tests/`: pytest (`python -m pytest`), uses a temporary database
- Dependencias: `requirements.txt` usa PySide6-Essentials (no el PySide6 completo, que pesa 3 veces más). Probado con Python 3.11 y 3.14.
- `main.py`: entry point. `import_library.py [folder]`: syncs the database. Version in `core/__init__.py`.
- Data: database in `~/.local/share/vostighard/vostighard.db` (`database_path()` moves the old one from the project folder once), backups next to it, settings in QSettings, thumbnails in `~/.cache/vostighard`. Nothing is written next to the code (the .deb installs it read-only in /usr/share/vostighard).
- Package: `python -m tools.build_deb` -> `dist/vostighard_<version>_all.deb`, depends on Ubuntu's python3-pyside6.*, python3-mpv, python3-mutagen, python3-dbus-next, libmpv2 and Qt image plugins (tested with those exact versions).

## Notas técnicas
- mpv necesita `LC_NUMERIC=C`; Qt lo cambia al crear la QApplication, por eso el Engine lo fija antes de crear mpv (si no, segfault con locale es_ES).
- Las portadas pueden ser una ruta o bytes (imagen incrustada); el cargador acepta las dos.
- Gapless: el Engine mantiene en mpv [tema actual, siguiente precargado] y reconoce las transiciones por `playlist_entry_id` (evento start-file). `PlayOrder.peek()` siempre coincide con `advance()` (hay una prueba al azar que lo verifica). `gapless-audio=weak` a propósito: `yes` remuestrearía todo a la frecuencia del primer tema.
- Botón "Bit-perfect" = volumen de mpv fijo en 100.
- Ecualizador: propiedad `af` de mpv con `@eq:lavfi=[volume=-XdB,equalizer=...]`; la preamplificación baja tanto como la banda más subida (no satura). Apagado por defecto; Bit-perfect lo pone en pausa. No cambia la frecuencia de salida.
- Normalización: ganancia por archivo con la opción `volume-gain` en `loadfile` (no contagia al siguiente; gapless intacto). Medición: mpv con `keep-open=always`, `ao=null` untimed, `af=@m:lavfi=[ebur128=metadata=1:peak=sample]`; se cargan los archivos con `pause=no` (keep-open deja pausado), se espera por sondeo `eof-reached` con el `playlist_entry_id` correcto (un observador no ve true -> true) y se lee `_get_property("af-metadata/m")` (es propiedad, no opción). Coincide con ffmpeg.
- `loadfile` de python-mpv hay que llamarlo con argumentos por nombre (`url=`, `flags=`) para obtener el `playlist_entry_id`.

## Estado actual
Funciona: escáner, colecciones (con exclusiones de discos/temas dentro de un artista), árbol, reproducción, modos, pesos, volumen, MPRIS (con portada y Raise), cola con historial y "A continuación", clic derecho en todos lados, portadas incrustadas, resaltado del tema que suena, arrastrar y soltar a colecciones, lanzador .desktop, backups automáticos y exportación de colecciones, pulido visual (íconos, encabezados con portada), recordar estado al cerrar (modo, colección, tema y posición, en pausa), búsqueda Ctrl+F, botón "Actualizar biblioteca" en segundo plano, Configuración (carpeta de música, buscar cambios al abrir, retomar, backups, borrar caché), estadísticas de escucha ("Escuchas" y "Más escuchados"), identidad de temas/álbumes/artistas movidos o renombrados, caché de portadas en disco, ecualizador de 10 bandas (botón EQ), normalización de volumen (por tema/álbum), reordenar la cola arrastrando, paquete .deb, licencia MIT, arrastre con tarjeta (portada, nombre, cantidad; la dibuja DragGhost dentro de la ventana porque en GNOME/Wayland Qt no muestra la imagen de arrastre) y colección destino iluminada, avisos en un cartel propio (Toast; los QToolTip no se ven en Wayland), temas repetidos al agregar: una sola pregunta (Agregar todo / Omitir los que ya están / Cancelar) si algo ya está (mismo archivo, `collection.overlap`) o hay mismo artista y título en otro archivo; omitir usa `missing_refs`, agregar todo usa `absorb` para no mostrar dos veces lo que quedó dentro de un artista/disco; la pregunta sale después de terminar el arrastre (drop diferido + pausa corta), y siempre que algo ya esté, aunque esté agregado tal cual. Historial atrás/adelante con los botones del mouse. Al encolar, el botón Cola destella y sube un "+N" (señal `Engine.queued`); excluir/incluir en el árbol de una colección funde los colores (`_change_with_fade`). El menú del árbol actúa sobre toda la selección; lo quitado/excluido queda gris `LEAVE_SECONDS` (20) en `Window.leaving` (los quitados se dibujan como filas fantasma, GHOST_ROLE) y después se desvanece y se oculta; los excluidos viejos solo se ven con "Ver excluidos". Carpetas de artistas en la Biblioteca (estilo Android): soltar un artista sobre otro (DragGrid.accept_drops_on_items, el destino se ilumina) crea una carpeta; sobre una carpeta, lo suma; "Mover a carpeta"/"Sacar de" en el menú (toda la selección); ícono mosaico 2x2; las carpetas van primero (alfabéticas) y después los artistas sueltos; página PAGE_FOLDER; el ← de un artista vuelve a su carpeta. No es una colección ni fusiona artistas. El importador mueve la pertenencia con los artistas movidos y se exporta en colecciones.json.

## Pendientes anotados
Ninguno por ahora. README.md (en español, para usuarios) explica instalación y uso: mantenerlo al día cuando cambie algo visible.

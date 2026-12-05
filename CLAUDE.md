# Vostighard

Gestor y reproductor de música de escritorio, para Ubuntu, en Python 3.14 con PySide6.
El usuario (Facundo) está aprendiendo Git: explicar los pasos de Git con calma y en español.
Todo el código, los comentarios y los textos de la interfaz van en español.

## Qué hace
- Escanea una carpeta de música (`/mnt/general/Musica`) y guarda artistas, álbumes y temas en SQLite.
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
- `core/`: scanner.py, importer.py, database.py (SQLite), colecciones.py, modos.py, pesos.py, portadas.py
- `player/`: motor.py (mpv, historial, cola, pesos), mpris.py (teclas de medios)
- `ui/ventana.py`: ventana principal (panel de colecciones, grilla de artistas y álbumes, tabla de temas, árbol de colección, barra de reproducción, panel de cola)
- `main.py`: arranque. La base `vostighard.db` se ignora en Git (se regenera con `importar_biblioteca.py`).

## Estado actual
Funciona: escáner, colecciones, árbol, reproducción, modos, pesos, volumen, MPRIS, cola con historial y "A continuación", clic derecho en todos lados.
Última tarea: la cola no mostraba los próximos temas porque `_refrescar_cola` en `ui/ventana.py` era la versión vieja (no manejaba los encabezados de texto). Comprobar que quedó resuelto.

## Pendientes anotados
- Reproducción gapless (precargar el siguiente tema).
- Resaltar el tema que suena en la lista de la colección.
- Quitar discos o temas sueltos dentro de un artista agregado a una colección.
- Arrastrar y soltar a colecciones.
- Archivo `.desktop` para que el control de medios aparezca en el escritorio.
- Pulido visual y animaciones.
- Posible control de volumen fijo a 100 para calidad bit-perfect.

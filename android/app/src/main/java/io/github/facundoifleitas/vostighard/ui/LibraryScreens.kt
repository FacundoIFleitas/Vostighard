package io.github.facundoifleitas.vostighard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.facundoifleitas.vostighard.data.Album
import io.github.facundoifleitas.vostighard.data.AlbumDetail
import io.github.facundoifleitas.vostighard.data.Artist
import io.github.facundoifleitas.vostighard.data.Folder
import io.github.facundoifleitas.vostighard.data.SourceRef
import io.github.facundoifleitas.vostighard.data.Track
import io.github.facundoifleitas.vostighard.playback.NORMALIZATION_MODES
import io.github.facundoifleitas.vostighard.playback.Output
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.combinedClickable
import androidx.lifecycle.compose.collectAsStateWithLifecycle

private val TILE = 140.dp

@Composable
private fun Grid(content: androidx.compose.foundation.lazy.grid.LazyGridScope.() -> Unit) {
    LazyVerticalGrid(
        columns = GridCells.Adaptive(TILE),
        contentPadding = PaddingValues(12.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
        modifier = Modifier.fillMaxSize(),
        content = content,
    )
}

@Composable
private fun Tile(label: String, detail: String? = null, onClick: () -> Unit, picture: @Composable () -> Unit) {
    Column(Modifier.clip(RoundedCornerShape(8.dp)).clickable(onClick = onClick)) {
        Box(Modifier.fillMaxWidth().aspectRatio(1f)) { picture() }
        Text(
            label, maxLines = 2, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
            style = MaterialTheme.typography.bodyMedium, modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
        )
        if (detail != null) {
            Text(detail, color = Muted, textAlign = TextAlign.Center, style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun ArtistTile(artist: Artist, onClick: () -> Unit) {
    val api = LocalApi.current
    Tile(artist.name, onClick = onClick) {
        Cover(api.cover("artist", artist.id), artist.name, Modifier.fillMaxSize())
    }
}

/** Like the desktop: the first four artists' pictures on a rounded tile. */
@Composable
private fun FolderTile(folder: Folder, members: List<Artist>, onClick: () -> Unit) {
    val api = LocalApi.current
    Tile(folder.name, plural(members.size, "artista", "artistas"), onClick) {
        Column(
            Modifier.fillMaxSize().clip(RoundedCornerShape(14.dp)).background(Raised).padding(8.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            for (row in 0 until 2) {
                Row(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (column in 0 until 2) {
                        val artist = members.getOrNull(row * 2 + column)
                        Box(Modifier.weight(1f).fillMaxSize().clip(RoundedCornerShape(4.dp)).background(Panel)) {
                            if (artist != null) {
                                Cover(api.cover("artist", artist.id, 160), artist.name, Modifier.fillMaxSize(), 4.dp, showName = false)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun LibraryScreen(onFolder: (Folder) -> Unit, onArtist: (Long) -> Unit, onSearch: () -> Unit, onUnpair: () -> Unit) {
    val api = LocalApi.current
    Loaded(Unit, { api.library() }) { library ->
        val loose = library.artists.filter { it.folderId == null }
        Grid {
            item(span = { GridItemSpan(maxLineSpan) }) {
                ScreenHeader("Artistas", plural(library.artists.size, "artista", "artistas")) {
                    OutputButton()
                    IconButton(onClick = onSearch) { Icon(Glyphs.Search, contentDescription = "Buscar") }
                    LibraryMenu(onUnpair)
                }
            }
            items(library.folders, key = { "folder-${it.id}" }) { folder ->
                FolderTile(folder, library.artists.filter { it.folderId == folder.id }) { onFolder(folder) }
            }
            items(loose, key = { "artist-${it.id}" }) { artist -> ArtistTile(artist) { onArtist(artist.id) } }
        }
    }
}

@Composable
private fun LibraryMenu(onUnpair: () -> Unit) {
    var open by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf(false) }
    var normalization by remember { mutableStateOf(false) }
    val app = app()
    val fade by app.fadePause.collectAsStateWithLifecycle()
    Box {
        IconButton(onClick = { open = true }) { Icon(Glyphs.More, contentDescription = "Más opciones") }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            DropdownMenuItem(text = { Text("Normalizar volumen") }, onClick = { open = false; normalization = true })
            DropdownMenuItem(
                text = { Text("Suavizar al pausar y reanudar") },
                trailingIcon = { Checkbox(checked = fade, onCheckedChange = null, colors = CheckboxDefaults.colors(checkedColor = Orange)) },
                onClick = { app.setFadePause(!fade) },
            )
            DropdownMenuItem(text = { Text("Desvincular este celular") }, onClick = { open = false; confirm = true })
        }
    }
    if (normalization) NormalizationDialog { normalization = false }
    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("Desvincular") },
            text = { Text("El celular deja de poder conectarse a la PC hasta que escanees un código nuevo. Para que la clave deje de servir también en la PC, borrala allá con python -m server revoke.") },
            confirmButton = { TextButton(onClick = { confirm = false; onUnpair() }) { Text("Desvincular") } },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("Cancelar") } },
        )
    }
}

@Composable
private fun NormalizationDialog(onDismiss: () -> Unit) {
    val app = app()
    val mode by app.normalization.collectAsStateWithLifecycle()
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Normalizar volumen") },
        text = {
            Column {
                Text(
                    "Iguala el volumen entre temas (por tema) o entre discos, respetando las diferencias dentro de cada uno (por álbum). Usa las mediciones que hizo la PC: actívala también allá, en Configuración, para que mida la biblioteca.",
                    color = Muted,
                )
                Spacer(Modifier.height(8.dp))
                for ((name, label) in NORMALIZATION_MODES) {
                    Row(
                        Modifier.fillMaxWidth().clickable { app.setNormalization(name) },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(
                            selected = mode == name, onClick = { app.setNormalization(name) },
                            colors = RadioButtonDefaults.colors(selectedColor = Orange),
                        )
                        Text(label)
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Listo") } },
    )
}

@Composable
fun FolderScreen(folderId: Long, name: String, onBack: () -> Unit, onArtist: (Long) -> Unit) {
    val api = LocalApi.current
    Loaded(folderId, { api.library().artists.filter { it.folderId == folderId } }) { members ->
        Grid {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Column {
                    ScreenHeader(name, plural(members.size, "artista", "artistas"), onBack)
                    PlayButton("folder", folderId, Modifier.padding(start = 12.dp, bottom = 8.dp))
                }
            }
            items(members, key = { it.id }) { artist -> ArtistTile(artist) { onArtist(artist.id) } }
        }
    }
}

@Composable
fun ArtistScreen(artistId: Long, onBack: () -> Unit, onAlbum: (Long) -> Unit) {
    val api = LocalApi.current
    Loaded(artistId, { api.artist(artistId) }) { artist ->
        Grid {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Column {
                    ScreenHeader(artist.name, onBack = onBack)
                    Row(Modifier.padding(horizontal = 4.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Cover(api.cover("artist", artist.id), artist.name, Modifier.size(120.dp))
                        Spacer(Modifier.width(16.dp))
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(plural(artist.albums.size, "álbum", "álbumes"), color = Muted)
                            PlayButton("artist", artist.id)
                            AddToCollectionButton(SourceRef("artist", artist.id), artist.name)
                        }
                    }
                }
            }
            items(artist.albums, key = { it.id }) { album -> AlbumTile(album) { onAlbum(album.id) } }
        }
    }
}

@Composable
private fun AlbumTile(album: Album, onClick: () -> Unit) {
    val api = LocalApi.current
    Tile(album.title, album.year?.toString(), onClick) {
        Cover(api.cover("album", album.id), album.title, Modifier.fillMaxSize())
    }
}

@Composable
fun AlbumScreen(albumId: Long, player: PlayerState?, onBack: () -> Unit, onArtist: (Long) -> Unit) {
    val api = LocalApi.current
    Loaded(albumId, { api.album(albumId) }) { album ->
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
            item { AlbumHeader(album, onBack, onArtist) }
            itemsIndexed(album.tracks, key = { _, t -> t.id }) { index, track ->
                TrackRow(track, "${index + 1}", player) { it.start("album", album.id, track.id) }
            }
        }
    }
}

/** A track: tap plays it (with what start() says), long press offers the queue. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun TrackRow(
    track: Track, number: String, player: PlayerState?, detail: String? = null,
    takeOut: (() -> Unit)? = null, indent: Dp = 0.dp, start: (Output) -> Unit,
) {
    val app = app()
    val output by app.output.collectAsStateWithLifecycle()
    val guest by app.guest.collectAsStateWithLifecycle()
    var menu by remember { mutableStateOf(false) }
    var adding by remember { mutableStateOf(false) }
    val playing = player?.mediaId == track.id.toString()
    Box {
        Row(
            Modifier.fillMaxWidth()
                .combinedClickable(enabled = output != null, onClick = { output?.let(start) }, onLongClick = { menu = true })
                .padding(start = 16.dp + indent, end = 16.dp, top = 12.dp, bottom = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(number, color = if (playing) Orange else Muted, modifier = Modifier.width(32.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    track.title, maxLines = 2, overflow = TextOverflow.Ellipsis,
                    color = if (playing) Orange else TextColor,
                    fontWeight = if (playing) FontWeight.Bold else FontWeight.Normal,
                )
                if (detail != null) {
                    Text(detail, color = Muted, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall)
                }
            }
            Text(formatDuration(track.duration), color = Muted, modifier = Modifier.padding(start = 12.dp))
        }
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("Reproducir a continuación") }, onClick = {
                menu = false
                output?.queue(listOf(track.id), playNext = true)
            })
            DropdownMenuItem(text = { Text("Agregar a la cola") }, onClick = {
                menu = false
                output?.queue(listOf(track.id), playNext = false)
            })
            if (!guest) {
                DropdownMenuItem(text = { Text("Agregar a una colección…") }, onClick = {
                    menu = false
                    adding = true
                })
            }
            if (takeOut != null && !guest) {
                DropdownMenuItem(text = { Text("Quitar de la colección") }, onClick = {
                    menu = false
                    takeOut()
                })
            }
        }
    }
    if (adding) AddToCollectionDialog(listOf(SourceRef("track", track.id)), "${track.title} · ${track.artist}") { adding = false }
}

/** Plays an album, artist, folder or collection in the chosen mode. */
@Composable
fun PlayButton(kind: String, id: Long, modifier: Modifier = Modifier) {
    val output by app().output.collectAsStateWithLifecycle()
    Button(enabled = output != null, onClick = { output?.start(kind, id) }, modifier = modifier) {
        Icon(Glyphs.Play, contentDescription = null, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(6.dp))
        Text("Reproducir")
    }
}

@Composable
private fun AlbumHeader(album: AlbumDetail, onBack: () -> Unit, onArtist: (Long) -> Unit) {
    val api = LocalApi.current
    Column {
        ScreenHeader(album.title, onBack = onBack)
        Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Cover(api.cover("album", album.id, 640), album.title, Modifier.size(150.dp))
            Spacer(Modifier.width(16.dp))
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    album.artist, color = LinkColor, style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.clickable { onArtist(album.artistId) },
                )
                val total = album.tracks.sumOf { it.duration ?: 0.0 }
                Text(
                    listOfNotNull(album.year?.toString(), plural(album.tracks.size, "tema", "temas"), formatDuration(total))
                        .filter { it.isNotEmpty() }.joinToString(" · "),
                    color = Muted, style = MaterialTheme.typography.bodySmall,
                )
                Spacer(Modifier.height(4.dp))
                PlayButton("album", album.id)
                AddToCollectionButton(SourceRef("album", album.id), "${album.title} · ${album.artist}")
            }
        }
    }
}

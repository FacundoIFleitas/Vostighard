package io.github.facundoifleitas.vostighard.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.combinedClickable
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import io.github.facundoifleitas.vostighard.data.SourceRef
import androidx.compose.foundation.background
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle

@Composable
fun CollectionsScreen(onOpen: (Long) -> Unit, onMostPlayed: () -> Unit) {
    val api = LocalApi.current
    val app = app()
    val output by app.output.collectAsStateWithLifecycle()
    val edits by app.collectionEdits.collectAsStateWithLifecycle()
    Loaded(edits, { api.collections() }) { collections ->
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                ScreenHeader("Colecciones", plural(collections.size, "colección", "colecciones")) { OutputButton() }
                CollectionRow("Más escuchados", "Los 100 temas que más sonaron", onClick = onMostPlayed) {
                    output?.start("most_played", 0)
                }
                if (collections.isEmpty()) {
                    Text("Todavía no hay colecciones: se arman con «A una colección» en un disco o artista, o manteniendo apretado un tema.",
                        color = Muted, modifier = Modifier.padding(16.dp))
                }
            }
            items(collections, key = { it.id }) { c ->
                CollectionRow(c.name, plural(c.tracks, "tema", "temas"), playable = c.tracks > 0, onClick = { onOpen(c.id) }) {
                    output?.start("collection", c.id)
                }
            }
        }
    }
}

@Composable
private fun CollectionRow(name: String, detail: String, playable: Boolean = true, onClick: () -> Unit, onPlay: () -> Unit) {
    val output by app().output.collectAsStateWithLifecycle()
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(name, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(detail, color = Muted, style = MaterialTheme.typography.bodySmall)
        }
        Box(
            Modifier.size(44.dp).clip(CircleShape).background(Orange)
                .clickable(enabled = output != null && playable, onClick = onPlay),
            contentAlignment = Alignment.Center,
        ) { Icon(Glyphs.Play, contentDescription = "Reproducir $name", tint = Background, modifier = Modifier.size(24.dp)) }
    }
}

@Composable
fun CollectionScreen(collectionId: Long, player: PlayerState?, onBack: () -> Unit, onArtist: (Long) -> Unit, onAlbum: (Long) -> Unit) {
    val api = LocalApi.current
    val app = app()
    val edits by app.collectionEdits.collectAsStateWithLifecycle()
    Loaded(collectionId to edits, { api.collection(collectionId) }) { c ->
        fun out(kind: String, id: Long, what: String) = takeOut(app, api, c.id, SourceRef(kind, id), what)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
            item {
                ScreenHeader(c.name, onBack = onBack)
                Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    PlayButton("collection", c.id)
                    ModeSelector()
                    Text("Mantené apretado algo para quitarlo de la colección.", color = Muted,
                        style = MaterialTheme.typography.bodySmall)
                }
            }
            if (c.artists.isNotEmpty()) item { Section("Artistas") }
            items(c.artists, key = { "artist-${it.id}" }) { a ->
                Entry(api.cover("artist", a.id, 160), a.name, null, onLongClick = { out("artist", a.id, a.name) }) { onArtist(a.id) }
            }
            if (c.albums.isNotEmpty()) item { Section("Discos") }
            items(c.albums, key = { "album-${it.id}" }) { al ->
                Entry(api.cover("album", al.id, 160), al.title, listOfNotNull(al.artist, al.year?.toString()).joinToString(" · "),
                    onLongClick = { out("album", al.id, al.title) }) { onAlbum(al.id) }
            }
            if (c.tracks.isNotEmpty()) item { Section("Temas") }
            items(c.tracks, key = { "track-${it.id}" }) { t ->
                TrackRow(t, "♪", player, detail = "${t.artist} · ${t.album}", takeOut = { out("track", t.id, t.title) }) {
                    it.start("collection", c.id, t.id)
                }
            }
        }
    }
}

/** The tracks that sounded most, here or on the PC, with how many times. */
@Composable
fun MostPlayedScreen(player: PlayerState?, onBack: () -> Unit) {
    val api = LocalApi.current
    Loaded(Unit, { api.mostPlayed() }) { played ->
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
            item {
                ScreenHeader("Más escuchados", onBack = onBack)
                Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    PlayButton("most_played", 0)
                    ModeSelector()
                    if (played.isEmpty()) Text("Todavía no se escuchó nada.", color = Muted)
                }
            }
            itemsIndexed(played, key = { _, p -> p.track.id }) { index, p ->
                TrackRow(p.track, "${index + 1}", player,
                    detail = "${p.track.artist} · ${plural(p.plays, "escucha", "escuchas")}") {
                    it.start("most_played", 0, p.track.id)
                }
            }
        }
    }
}

@Composable
fun Section(title: String) {
    Text(title, color = Orange, style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(start = 16.dp, top = 20.dp, bottom = 4.dp))
}

@Composable
fun Entry(cover: String, title: String, detail: String?, onLongClick: (() -> Unit)? = null, onClick: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Box {
    Row(
        Modifier.fillMaxWidth()
            .combinedClickable(onClick = onClick, onLongClick = onLongClick?.let { { menu = true } })
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Cover(cover, title, Modifier.size(52.dp), 4.dp, showName = false)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (detail != null) Text(detail, color = Muted, style = MaterialTheme.typography.bodySmall, maxLines = 1)
        }
    }
    if (onLongClick != null) {
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("Quitar de la colección") }, onClick = {
                menu = false
                onLongClick()
            })
        }
    }
    }
}

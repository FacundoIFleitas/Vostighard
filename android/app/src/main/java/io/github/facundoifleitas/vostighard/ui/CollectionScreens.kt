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
fun CollectionsScreen(onOpen: (Long) -> Unit) {
    val api = LocalApi.current
    val sequencer by app().sequencer.collectAsStateWithLifecycle()
    Loaded(Unit, { api.collections() }) { collections ->
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                ScreenHeader("Colecciones", plural(collections.size, "colección", "colecciones"))
                if (collections.isEmpty()) {
                    Text("Todavía no hay colecciones: se crean en la PC.", color = Muted, modifier = Modifier.padding(16.dp))
                }
            }
            items(collections, key = { it.id }) { c ->
                Row(
                    Modifier.fillMaxWidth().clickable { onOpen(c.id) }.padding(horizontal = 16.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(c.name, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(plural(c.tracks, "tema", "temas"), color = Muted, style = MaterialTheme.typography.bodySmall)
                    }
                    Box(
                        Modifier.size(44.dp).clip(CircleShape).background(Orange)
                            .clickable(enabled = sequencer != null && c.tracks > 0) { sequencer?.start("collection", c.id) },
                        contentAlignment = Alignment.Center,
                    ) { Icon(Glyphs.Play, contentDescription = "Reproducir ${c.name}", tint = Background, modifier = Modifier.size(24.dp)) }
                }
            }
        }
    }
}

@Composable
fun CollectionScreen(collectionId: Long, player: PlayerState?, onBack: () -> Unit, onArtist: (Long) -> Unit, onAlbum: (Long) -> Unit) {
    val api = LocalApi.current
    Loaded(collectionId, { api.collection(collectionId) }) { c ->
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
            item {
                ScreenHeader(c.name, onBack = onBack)
                Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    PlayButton("collection", c.id)
                    ModeSelector()
                }
            }
            if (c.artists.isNotEmpty()) item { Section("Artistas") }
            items(c.artists, key = { "artist-${it.id}" }) { a ->
                Entry(api.cover("artist", a.id, 160), a.name, null) { onArtist(a.id) }
            }
            if (c.albums.isNotEmpty()) item { Section("Discos") }
            items(c.albums, key = { "album-${it.id}" }) { al ->
                Entry(api.cover("album", al.id, 160), al.title, listOfNotNull(al.artist, al.year?.toString()).joinToString(" · ")) { onAlbum(al.id) }
            }
            if (c.tracks.isNotEmpty()) item { Section("Temas") }
            items(c.tracks, key = { "track-${it.id}" }) { t ->
                TrackRow(t, "♪", player, detail = "${t.artist} · ${t.album}") { it.start("collection", c.id, t.id) }
            }
        }
    }
}

@Composable
private fun Section(title: String) {
    Text(title, color = Orange, style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(start = 16.dp, top = 20.dp, bottom = 4.dp))
}

@Composable
private fun Entry(cover: String, title: String, detail: String?, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Cover(cover, title, Modifier.size(52.dp), 4.dp, showName = false)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (detail != null) Text(detail, color = Muted, style = MaterialTheme.typography.bodySmall, maxLines = 1)
        }
    }
}

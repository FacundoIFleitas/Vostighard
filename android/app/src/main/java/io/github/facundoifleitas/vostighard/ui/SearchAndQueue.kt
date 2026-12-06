package io.github.facundoifleitas.vostighard.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.facundoifleitas.vostighard.data.NoSessionException
import io.github.facundoifleitas.vostighard.data.QueueRow
import io.github.facundoifleitas.vostighard.data.SearchResults
import kotlinx.coroutines.delay

private const val SEARCH_DELAY_MS = 300L

@Composable
fun SearchScreen(player: PlayerState?, onBack: () -> Unit, onArtist: (Long) -> Unit, onAlbum: (Long) -> Unit) {
    val api = LocalApi.current
    var query by rememberSaveable { mutableStateOf("") }
    var typed by remember { mutableStateOf(query) }   // what was searched, after a short pause
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { if (query.isEmpty()) focus.requestFocus() }
    LaunchedEffect(query) {
        delay(SEARCH_DELAY_MS)
        typed = query.trim()
    }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader("Buscar", onBack = onBack)
        OutlinedTextField(
            value = query, onValueChange = { query = it }, singleLine = true,
            placeholder = { Text("Artista, disco o tema") },
            leadingIcon = { Icon(Glyphs.Search, contentDescription = null) },
            colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Orange, cursorColor = Orange),
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp).focusRequester(focus),
        )
        if (typed.isEmpty()) {
            Text("Sin importar mayúsculas ni acentos: \"charly garcia\" encuentra \"García\".",
                color = Muted, modifier = Modifier.padding(16.dp))
            return@Column
        }
        Loaded(typed, { api.search(typed) }) { results -> Results(results, player, onArtist, onAlbum) }
    }
}

@Composable
private fun Results(results: SearchResults, player: PlayerState?, onArtist: (Long) -> Unit, onAlbum: (Long) -> Unit) {
    val api = LocalApi.current
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
        if (results.artists.isEmpty() && results.albums.isEmpty() && results.tracks.isEmpty()) {
            item { Text("No se encontró nada.", color = Muted, modifier = Modifier.padding(16.dp)) }
        }
        if (results.artists.isNotEmpty()) item { Section("Artistas") }
        items(results.artists, key = { "artist-${it.id}" }) { a ->
            Entry(api.cover("artist", a.id, 160), a.name, null) { onArtist(a.id) }
        }
        if (results.albums.isNotEmpty()) item { Section("Discos") }
        items(results.albums, key = { "album-${it.id}" }) { al ->
            Entry(api.cover("album", al.id, 160), al.title, listOfNotNull(al.artist, al.year?.toString()).joinToString(" · ")) { onAlbum(al.id) }
        }
        if (results.tracks.isNotEmpty()) item { Section("Temas") }
        items(results.tracks, key = { "track-${it.id}" }) { t ->
            TrackRow(t, "♪", player, detail = "${t.artist} · ${t.album}") { it.start("album", t.albumId, t.id) }
        }
    }
}

/** Like the desktop's queue panel: what comes next, what is queued and the history. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun QueueScreen(player: PlayerState?, onBack: () -> Unit) {
    val api = LocalApi.current
    val sequencer by app().sequencer.collectAsStateWithLifecycle()
    val changes by (sequencer?.changes ?: remember { kotlinx.coroutines.flow.MutableStateFlow(0) }).collectAsStateWithLifecycle()
    Column(Modifier.fillMaxSize()) {
        ScreenHeader("Cola", onBack = onBack)
        Loaded(player?.mediaId to changes, {
            try {
                api.queueView()
            } catch (e: NoSessionException) {
                emptyList()
            }
        }) { rows ->
            if (rows.isEmpty()) {
                Text("No hay nada sonando.", color = Muted, modifier = Modifier.padding(16.dp))
                return@Loaded
            }
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
                items(rows.size) { i -> QueueEntry(rows[i]) }
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun QueueEntry(row: QueueRow) {
    val sequencer by app().sequencer.collectAsStateWithLifecycle()
    val track = row.track
    if (track == null) {
        Section(row.header.orEmpty())
        return
    }
    var menu by remember { mutableStateOf(false) }
    val current = row.state == "current"
    val past = row.state == "past"
    Box {
        Row(
            Modifier.fillMaxWidth()
                .combinedClickable(
                    enabled = !current,
                    onClick = { sequencer?.jump(track.id) },
                    onLongClick = { if (row.state == "queued") menu = true },
                )
                .padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(if (current) "▶" else if (row.state == "queued") "+" else "", color = Orange, modifier = Modifier.width(28.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    track.title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    color = when {
                        current -> Orange
                        past -> Muted
                        else -> TextColor
                    },
                    fontWeight = if (current) FontWeight.Bold else FontWeight.Normal,
                )
                Text("${track.artist} · ${track.album}", color = Muted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.bodySmall)
            }
            Text(formatDuration(track.duration), color = Muted, modifier = Modifier.padding(start = 12.dp))
        }
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("Quitar de la cola") }, onClick = {
                menu = false
                sequencer?.dequeue(track.id)
            })
        }
    }
}

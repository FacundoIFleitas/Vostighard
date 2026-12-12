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
import io.github.facundoifleitas.vostighard.data.Album
import io.github.facundoifleitas.vostighard.data.AlbumDetail
import io.github.facundoifleitas.vostighard.data.ArtistDetail
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.produceState
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.unit.Dp
import java.io.IOException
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

/** A collection as a tree, like on the PC: artists open into their albums and albums into
 *  their tracks, so a disc or track inside an artist can be taken out (it stays grey, to
 *  include it back). */
@Composable
fun CollectionScreen(collectionId: Long, player: PlayerState?, onBack: () -> Unit, onArtist: (Long) -> Unit, onAlbum: (Long) -> Unit) {
    val api = LocalApi.current
    val app = app()
    val edits by app.collectionEdits.collectAsStateWithLifecycle()
    val guest by app.guest.collectAsStateWithLifecycle()
    val open = remember(collectionId) { mutableStateListOf<String>() }
    Loaded(collectionId, { api.collection(collectionId) }) { first ->
        var c by remember { mutableStateOf(first) }
        val startEdits = remember { edits }
        LaunchedEffect(edits) {
            if (edits != startEdits) {
                try {
                    c = api.collection(collectionId)
                } catch (e: IOException) {
                    app.notify("No se pudo actualizar la colección")
                }
            }
        }
        val excluded = c.excluded.map { it.kind to it.id }.toSet()
        val tree = Tree(c.id, excluded, open, player, onAlbum, canEdit = !guest)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 12.dp)) {
            item {
                ScreenHeader(c.name, onBack = onBack)
                Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    PlayButton("collection", c.id)
                    ModeSelector()
                    Text(if (guest) "Tocá un artista o disco para abrirlo."
                        else "Tocá un artista o disco para abrirlo; mantené apretado algo para quitarlo de la colección.",
                        color = Muted, style = MaterialTheme.typography.bodySmall)
                }
            }
            if (c.artists.isNotEmpty()) item { Section("Artistas") }
            items(c.artists, key = { "artist-${it.id}" }) { a ->
                val key = "artist-${a.id}"
                Column {
                    Node(api.cover("artist", a.id, 160), a.name, null, 0.dp, expanded = key in open, actions = listOfNotNull(
                        "Ir al artista" to { onArtist(a.id) },
                        ("Quitar de la colección" to { takeOut(app, api, c.id, SourceRef("artist", a.id), a.name) }).takeIf { !guest },
                    )) { open.toggle(key) }
                    if (key in open) {
                        val artist by produceState<ArtistDetail?>(null, a.id) { value = fetch { api.artist(a.id) } }
                        artist?.albums?.forEach { al -> tree.AlbumNode(al, INDENT) } ?: Waiting(INDENT)
                    }
                }
            }
            if (c.albums.isNotEmpty()) item { Section("Discos") }
            items(c.albums, key = { "album-${it.id}" }) { al -> tree.AlbumNode(al, 0.dp, direct = true) }
            if (c.tracks.isNotEmpty()) item { Section("Temas") }
            items(c.tracks, key = { "track-${it.id}" }) { t ->
                TrackRow(t, "♪", player, detail = "${t.artist} · ${t.album}",
                    takeOut = { takeOut(app, api, c.id, SourceRef("track", t.id), t.title) }) {
                    it.start("collection", c.id, t.id)
                }
            }
        }
    }
}

private val INDENT = 28.dp

private fun MutableList<String>.toggle(key: String) {
    if (!remove(key)) add(key)
}

private suspend fun <T> fetch(call: suspend () -> T): T? = try {
    call()
} catch (e: IOException) {
    null
}

private class Tree(
    val collectionId: Long,
    val excluded: Set<Pair<String, Long>>,
    val open: MutableList<String>,
    val player: PlayerState?,
    val onAlbum: (Long) -> Unit,
    val canEdit: Boolean,
) {
    @Composable
    fun AlbumNode(al: Album, indent: Dp, direct: Boolean = false) {
        val api = LocalApi.current
        val app = app()
        val key = "album-${al.id}"
        val out = ("album" to al.id) in excluded
        val ref = SourceRef("album", al.id)
        val detail = if (direct) listOfNotNull(al.artist, al.year?.toString()).joinToString(" · ") else al.year?.toString()
        Column {
            Node(
                api.cover("album", al.id, 160), al.title, detail, indent, expanded = !out && key in open, faded = out,
                actions = if (out) listOfNotNull(("Volver a incluir" to { includeBack(app, api, collectionId, ref, al.title) }).takeIf { canEdit })
                else listOfNotNull("Ir al disco" to { onAlbum(al.id) },
                    ("Quitar de la colección" to { takeOut(app, api, collectionId, ref, al.title) }).takeIf { canEdit }),
            ) { if (!out) open.toggle(key) }
            if (!out && key in open) {
                val album by produceState<AlbumDetail?>(null, al.id) { value = fetch { api.album(al.id) } }
                album?.tracks?.forEachIndexed { index, t ->
                    val tref = SourceRef("track", t.id)
                    if (("track" to t.id) in excluded) {
                        Node(null, t.title, "${index + 1}", indent + INDENT, expanded = null, faded = true,
                            actions = listOfNotNull(("Volver a incluir" to { includeBack(app, api, collectionId, tref, t.title) }).takeIf { canEdit })) {}
                    } else {
                        TrackRow(t, "${index + 1}", player, indent = indent + INDENT,
                            takeOut = { takeOut(app, api, collectionId, tref, t.title) }) {
                            it.start("collection", collectionId, t.id)
                        }
                    }
                } ?: Waiting(indent + INDENT)
            }
        }
    }
}

@Composable
private fun Waiting(indent: Dp) {
    Text("Cargando…", color = Muted, modifier = Modifier.padding(start = 16.dp + indent, top = 8.dp, bottom = 8.dp))
}

/** A row of the tree: tap opens it (expanded = null: nothing to open), long press shows actions;
 *  faded while taken out. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Node(
    cover: String?, title: String, detail: String?, indent: Dp, expanded: Boolean?, faded: Boolean = false,
    actions: List<Pair<String, () -> Unit>>, onClick: () -> Unit,
) {
    var menu by remember { mutableStateOf(false) }
    Box {
        Row(
            Modifier.fillMaxWidth().alpha(if (faded) 0.4f else 1f)
                .combinedClickable(onClick = onClick, onLongClick = { menu = actions.isNotEmpty() })
                .padding(start = 8.dp + indent, end = 16.dp, top = 6.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                when (expanded) { null -> ""; true -> "▾"; false -> "▸" },
                color = Muted, modifier = Modifier.width(20.dp),
            )
            if (cover != null) {
                Cover(cover, title, Modifier.size(44.dp), 4.dp, showName = false)
                Spacer(Modifier.width(12.dp))
            }
            Column(Modifier.weight(1f)) {
                Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis)
                val note = listOfNotNull(detail?.takeIf { it.isNotEmpty() }, if (faded) "fuera de la colección" else null)
                if (note.isNotEmpty()) {
                    Text(note.joinToString(" · "), color = Muted, style = MaterialTheme.typography.bodySmall, maxLines = 1)
                }
            }
        }
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            actions.forEach { (label, action) ->
                DropdownMenuItem(text = { Text(label) }, onClick = {
                    menu = false
                    action()
                })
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
fun Entry(cover: String, title: String, detail: String?, onClick: () -> Unit) {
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

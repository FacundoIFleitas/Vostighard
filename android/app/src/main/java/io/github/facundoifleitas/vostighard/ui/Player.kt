package io.github.facundoifleitas.vostighard.ui

import android.content.ComponentName
import androidx.annotation.OptIn
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.SliderState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.common.util.Util
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import io.github.facundoifleitas.vostighard.playback.FORMAT_EXTRA
import io.github.facundoifleitas.vostighard.playback.PC
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import io.github.facundoifleitas.vostighard.playback.PlaybackService
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay

/** What the playback service is doing, as Compose state. */
class PlayerState(val controller: MediaController) : Player.Listener {
    var mediaId by mutableStateOf<String?>(null)
    var title by mutableStateOf("")
    var artist by mutableStateOf("")
    var album by mutableStateOf("")
    var artwork by mutableStateOf<String?>(null)
    var format by mutableStateOf("")
    var isPlaying by mutableStateOf(false)
    var hasMedia by mutableStateOf(false)
    var failed by mutableStateOf(false)

    init {
        controller.addListener(this)
        refresh()
    }

    override fun onEvents(player: Player, events: Player.Events) = refresh()

    private fun refresh() {
        val m = controller.mediaMetadata
        mediaId = controller.currentMediaItem?.mediaId
        title = m.title?.toString().orEmpty()
        artist = m.artist?.toString().orEmpty()
        album = m.albumTitle?.toString().orEmpty()
        artwork = m.artworkUri?.toString()
        format = m.extras?.getString(FORMAT_EXTRA).orEmpty()
        isPlaying = controller.isPlaying
        hasMedia = controller.mediaItemCount > 0
        failed = controller.playerError != null
    }

    /** Play or pause; after a lost connection, play loads the song again where it stopped. */
    @OptIn(UnstableApi::class)
    fun toggle() {
        Util.handlePlayPauseButtonAction(controller)
    }

    fun release() = controller.removeListener(this)
}

private const val CONNECTION_LOST = "Se cortó la conexión con la PC: tocá ▶ para seguir"

/** Connects to the playback service while the screen exists. */
@Composable
fun rememberPlayerState(): PlayerState? {
    val context = LocalContext.current
    var state by remember { mutableStateOf<PlayerState?>(null) }
    DisposableEffect(Unit) {
        val token = SessionToken(context, ComponentName(context, PlaybackService::class.java))
        val future = MediaController.Builder(context, token).buildAsync()
        future.addListener({ state = PlayerState(future.get()) }, ContextCompat.getMainExecutor(context))
        onDispose {
            state?.release()
            state = null
            MediaController.releaseFuture(future)
        }
    }
    return state
}

@Composable
fun MiniPlayer(player: PlayerState, onOpen: () -> Unit) {
    if (!player.hasMedia) return
    Row(
        Modifier.fillMaxWidth().background(Panel).clickable(onClick = onOpen)
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Cover(player.artwork, player.album, Modifier.size(48.dp), 4.dp, showName = false)
        Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
            Text(player.title, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (player.failed) {
                Text(CONNECTION_LOST, color = Orange, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall)
            } else {
                val kind by app().outputKind.collectAsStateWithLifecycle()
                Text(if (kind == PC) "En la PC · ${player.artist}" else player.artist, color = Muted, maxLines = 1,
                    overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodySmall)
            }
        }
        IconButton(onClick = player::toggle) {
            Icon(if (player.isPlaying) Glyphs.Pause else Glyphs.Play, contentDescription = if (player.isPlaying) "Pausa" else "Reproducir")
        }
        IconButton(onClick = { player.controller.seekToNext() }) { Icon(Glyphs.Next, contentDescription = "Siguiente") }
    }
}

@Composable
fun NowPlayingScreen(player: PlayerState?, onBack: () -> Unit, onQueue: () -> Unit) {
    if (player == null) return
    var position by remember { mutableLongStateOf(0L) }
    var duration by remember { mutableLongStateOf(0L) }
    var dragging by remember { mutableStateOf(false) }
    var dragValue by remember { mutableFloatStateOf(0f) }
    LaunchedEffect(player) {
        while (true) {
            position = player.controller.currentPosition
            duration = player.controller.duration.coerceAtLeast(0L)
            delay(500)
        }
    }
    Column(Modifier.fillMaxSize()) {
        val app = app()
        val kind by app.outputKind.collectAsStateWithLifecycle()
        val pc by app.pc.collectAsStateWithLifecycle()
        ScreenHeader(if (kind == PC) "Sonando en la PC" else "Sonando", onBack = onBack) {
            OutputButton()
            IconButton(onClick = onQueue) { Icon(Glyphs.Queue, contentDescription = "Cola") }
        }
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Cover(player.artwork, player.album, Modifier.fillMaxWidth().aspectRatio(1f), 8.dp, showName = false)
            Spacer(Modifier.height(6.dp))
            Text(player.title, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(listOf(player.artist, player.album).filter { it.isNotEmpty() }.joinToString(" — "),
                color = Muted, textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (player.failed) {
                Text(CONNECTION_LOST, color = Orange, textAlign = TextAlign.Center)
            } else if (player.format.isNotEmpty()) {
                Text(player.format, color = Orange, style = MaterialTheme.typography.labelMedium)
            }
            val seek = remember { SliderState(0f) }
            LaunchedEffect(position, duration) {
                if (!dragging) seek.value = if (duration > 0) position.toFloat() / duration else 0f
            }
            Slider(
                seek,
                { dragging = true; dragValue = it; seek.value = it },
                onValueChangeFinished = {
                    player.controller.seekTo((dragValue * duration).toLong())
                    dragging = false
                },
                colors = SliderDefaults.colors(thumbColor = Orange, activeTrackColor = Orange, inactiveTrackColor = Raised),
            )
            Row(Modifier.fillMaxWidth()) {
                Text(formatDuration((if (dragging) dragValue * duration else position.toFloat()) / 1000.0), color = Muted, style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.weight(1f))
                Text(formatDuration(duration / 1000.0), color = Muted, style = MaterialTheme.typography.bodySmall)
            }
            ModeSelector()
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                IconButton(onClick = { player.controller.seekToPrevious() }, modifier = Modifier.size(56.dp)) {
                    Icon(Glyphs.Previous, contentDescription = "Anterior", modifier = Modifier.size(32.dp))
                }
                Box(
                    Modifier.size(72.dp).clip(CircleShape).background(Orange).clickable(onClick = player::toggle),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(if (player.isPlaying) Glyphs.Pause else Glyphs.Play, contentDescription = if (player.isPlaying) "Pausa" else "Reproducir",
                        tint = Background, modifier = Modifier.size(36.dp))
                }
                IconButton(onClick = { player.controller.seekToNext() }, modifier = Modifier.size(56.dp)) {
                    Icon(Glyphs.Next, contentDescription = "Siguiente", modifier = Modifier.size(32.dp))
                }
            }
            if (kind == PC) pc?.let { PcControls(it) }
            Spacer(Modifier.height(12.dp))
        }
    }
}

val MODES = listOf("decay" to "Decaimiento", "shuffle" to "Aleatorio", "sequential" to "En orden")

/** The play mode, shared with what is playing (the PC changes what comes next). */
@Composable
fun ModeSelector(modifier: Modifier = Modifier) {
    val app = app()
    val output by app.output.collectAsStateWithLifecycle()
    val mode by (output?.mode ?: app.playMode).collectAsStateWithLifecycle()
    FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((name, label) in MODES) {
            FilterChip(
                selected = mode == name,
                onClick = { output?.setMode(name) ?: app.setPlayMode(name) },
                label = { Text(label) },
                colors = FilterChipDefaults.filterChipColors(
                    selectedContainerColor = Orange, selectedLabelColor = Background,
                ),
            )
        }
    }
}

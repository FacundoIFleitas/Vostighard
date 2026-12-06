package io.github.facundoifleitas.vostighard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import coil3.compose.AsyncImagePainter
import io.github.facundoifleitas.vostighard.VostighardApp
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.data.NotPairedException
import kotlin.coroutines.cancellation.CancellationException
import kotlinx.coroutines.delay
import coil3.network.HttpException

val LocalApi = staticCompositionLocalOf<Api> { error("Api not provided") }

@Composable
fun app(): VostighardApp = LocalContext.current.applicationContext as VostighardApp

private val tones = listOf(0xFF2A2420, 0xFF242A2A, 0xFF262230, 0xFF2A2226, 0xFF222A22, 0xFF2A2A22)

private fun tone(text: String) = Color(tones[text.sumOf { it.code } % tones.size])

/** A cover shown whole (dark bands if it isn't square); the name on a coloured square if there is none. */
private const val COVER_RETRIES = 3

@Composable
fun Cover(url: String?, name: String, modifier: Modifier = Modifier, corner: Dp = 6.dp, showName: Boolean = true) {
    var loaded by remember(url) { mutableStateOf(false) }
    var attempt by remember(url) { mutableIntStateOf(0) }
    var retry by remember(url) { mutableStateOf(false) }
    LaunchedEffect(retry) {
        if (retry) {   // a failed download (not "no image", which is a 404) gets a few more tries
            delay(1500L * (attempt + 1))
            attempt++
            retry = false
        }
    }
    Box(
        modifier.clip(RoundedCornerShape(corner)).background(if (loaded) CoverBack else tone(name)),
        contentAlignment = Alignment.Center,
    ) {
        if (!loaded && showName) {
            Text(
                name, color = Orange, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
                maxLines = 4, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleSmall,
                modifier = Modifier.padding(10.dp),
            )
        }
        if (url != null) {
            AsyncImage(
                model = if (attempt == 0) url else "$url&retry=$attempt", contentDescription = null,
                contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize(),
                onState = { state ->
                    loaded = state is AsyncImagePainter.State.Success
                    if (state is AsyncImagePainter.State.Error && attempt < COVER_RETRIES && !isMissing(state)) {
                        retry = true
                    }
                },
            )
        }
    }
}

@Composable
fun ScreenHeader(title: String, subtitle: String? = null, onBack: (() -> Unit)? = null, actions: @Composable () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(start = 4.dp, end = 4.dp, top = 8.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        if (onBack != null) {
            IconButton(onClick = onBack) { Icon(Glyphs.Back, contentDescription = "Volver") }
        }
        Column(Modifier.weight(1f).padding(start = if (onBack == null) 12.dp else 0.dp)) {
            Text(title, style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (subtitle != null) {
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = Muted, maxLines = 1)
            }
        }
        actions()
    }
}

/** Loads something from the PC and shows it, a spinner meanwhile, or the error with a retry. */
@Composable
fun <T> Loaded(key: Any?, load: suspend () -> T, content: @Composable (T) -> Unit) {
    var result by remember(key) { mutableStateOf<Result<T>?>(null) }
    var attempt by remember(key) { mutableIntStateOf(0) }
    LaunchedEffect(key, attempt) {
        result = null
        result = try {
            Result.success(load())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
    }
    val current = result
    when {
        current == null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            CircularProgressIndicator(Modifier.size(36.dp))
        }
        current.isSuccess -> content(current.getOrThrow())
        else -> ErrorView(current.exceptionOrNull()) { attempt++ }
    }
}

@Composable
fun ErrorView(error: Throwable?, retry: () -> Unit) {
    val app = app()
    Column(
        Modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        if (error is NotPairedException) {
            Text("La PC ya no reconoce este celular.", style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
            Text("Puede que lo hayas desvinculado. Generá un código nuevo en la PC.", color = Muted, textAlign = TextAlign.Center)
            Button(onClick = { app.pairing.forget() }) { Text("Vincular de nuevo") }
        } else {
            Text("No se puede conectar con la PC.", style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
            Text(
                "Revisá que Tailscale esté activo en el celular y que la PC esté prendida.",
                color = Muted, textAlign = TextAlign.Center,
            )
            Button(onClick = retry) { Text("Reintentar") }
        }
    }
}

private fun isMissing(state: AsyncImagePainter.State.Error) =
    (state.result.throwable as? HttpException)?.response?.code == 404

fun formatDuration(seconds: Double?): String {
    if (seconds == null || seconds.isNaN() || seconds < 0) return ""
    val total = seconds.toLong()
    val h = total / 3600
    val m = total % 3600 / 60
    val s = total % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
}

fun plural(n: Int, one: String, many: String) = "$n ${if (n == 1) one else many}"

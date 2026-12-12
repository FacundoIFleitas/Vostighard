package io.github.facundoifleitas.vostighard

import android.app.Application
import coil3.ImageLoader
import coil3.PlatformContext
import coil3.SingletonImageLoader
import coil3.network.okhttp.OkHttpNetworkFetcherFactory
import coil3.request.crossfade
import io.github.facundoifleitas.vostighard.data.AuthInterceptor
import io.github.facundoifleitas.vostighard.data.Pairing
import io.github.facundoifleitas.vostighard.playback.Output
import io.github.facundoifleitas.vostighard.playback.PHONE
import io.github.facundoifleitas.vostighard.playback.PcPlayer
import io.github.facundoifleitas.vostighard.playback.Sequencer
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import androidx.core.content.edit
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class VostighardApp : Application(), SingletonImageLoader.Factory {
    lateinit var pairing: Pairing
        private set

    /** One client for the API, the covers and the audio: it adds the key only for the paired PC. */
    val http: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .addInterceptor(AuthInterceptor(pairing))
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .build()
    }

    /** For work that should outlive a screen, like an edit sent to the PC. */
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    /** Bumped after the phone edits a collection, so the screens showing them reload. */
    val collectionEdits = MutableStateFlow(0)

    /** Set while the playback service runs (same process). */
    val sequencer = MutableStateFlow<Sequencer?>(null)
    val pc = MutableStateFlow<PcPlayer?>(null)

    /** Where the buttons act: the phone's sequencer or the PC; null until the service runs. */
    val output = MutableStateFlow<Output?>(null)

    private val outputState by lazy {
        MutableStateFlow(getSharedPreferences("player", MODE_PRIVATE).getString("output", PHONE) ?: PHONE)
    }
    val outputKind: StateFlow<String> get() = outputState

    fun setOutputKind(kind: String) {
        outputState.value = kind
        getSharedPreferences("player", MODE_PRIVATE).edit { putString("output", kind) }
    }

    private val modeState by lazy {
        MutableStateFlow(getSharedPreferences("player", MODE_PRIVATE).getString("mode", "decay") ?: "decay")
    }
    val playMode: StateFlow<String> get() = modeState

    fun setPlayMode(mode: String) {
        modeState.value = mode
        getSharedPreferences("player", MODE_PRIVATE).edit { putString("mode", mode) }
    }

    private val fadeState by lazy {
        MutableStateFlow(getSharedPreferences("player", MODE_PRIVATE).getBoolean("fade_pause", true))
    }
    /** Soften pausing and resuming. */
    val fadePause: StateFlow<Boolean> get() = fadeState

    fun setFadePause(on: Boolean) {
        fadeState.value = on
        getSharedPreferences("player", MODE_PRIVATE).edit { putBoolean("fade_pause", on) }
    }

    private val normalizationState by lazy {
        MutableStateFlow(getSharedPreferences("player", MODE_PRIVATE).getString("normalization", "off") ?: "off")
    }
    val normalization: StateFlow<String> get() = normalizationState

    fun setNormalization(mode: String) {
        normalizationState.value = mode
        getSharedPreferences("player", MODE_PRIVATE).edit { putString("normalization", mode) }
    }

    private val guestState by lazy {
        MutableStateFlow(getSharedPreferences("player", MODE_PRIVATE).getBoolean("guest", false))
    }
    /** A guest's phone only listens: no collection editing, no PC control (the PC refuses them too). */
    val guest: StateFlow<Boolean> get() = guestState

    fun setGuest(on: Boolean) {
        guestState.value = on
        getSharedPreferences("player", MODE_PRIVATE).edit { putBoolean("guest", on) }
        if (on && outputKind.value != PHONE) setOutputKind(PHONE)
    }

    private val noticeFlow = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val notices: SharedFlow<String> get() = noticeFlow

    fun notify(text: String) {
        noticeFlow.tryEmit(text)
    }

    override fun onCreate() {
        super.onCreate()
        pairing = Pairing(this)
    }

    override fun newImageLoader(context: PlatformContext): ImageLoader =
        ImageLoader.Builder(context)
            .components { add(OkHttpNetworkFetcherFactory(callFactory = { http })) }
            .crossfade(true)
            .build()
}

package io.github.facundoifleitas.vostighard.playback

import android.app.PendingIntent
import android.content.Intent
import androidx.annotation.OptIn
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.ForwardingPlayer
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSourceBitmapLoader
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.CacheBitmapLoader
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import io.github.facundoifleitas.vostighard.MainActivity
import io.github.facundoifleitas.vostighard.VostighardApp
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

/** Plays in the background, with the notification, lock screen and headset controls. */
@OptIn(UnstableApi::class)
class PlaybackService : MediaSessionService() {
    private var session: MediaSession? = null
    private var sequencer: Sequencer? = null
    private var pc: PcPlayer? = null
    private var exo: ExoPlayer? = null
    private val scope = MainScope()

    override fun onCreate() {
        super.onCreate()
        val app = application as VostighardApp
        val dataSource = OkHttpDataSource.Factory(app.http)
        val gain = GainProcessor()
        scope.launch { app.normalization.collect { gain.mode = it } }
        val player = ExoPlayer.Builder(this, gainRenderers(this, gain))
            .setMediaSourceFactory(DefaultMediaSourceFactory(dataSource))
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
                    .build(),
                true,
            )
            .setHandleAudioBecomingNoisy(true)
            .setWakeMode(C.WAKE_MODE_NETWORK)
            .build()
        exo = player
        val sequencer = Sequencer(app, player, scope)
        this.sequencer = sequencer
        app.sequencer.value = sequencer
        val openApp = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val pc = PcPlayer(app, scope)
        this.pc = pc
        app.pc.value = pc
        val phoneOrder = ServerOrder(player, sequencer, app)
        val pcOrder = PcOrder(pc)
        session = MediaSession.Builder(this, if (app.outputKind.value == PC) pcOrder else phoneOrder)
            .setBitmapLoader(CacheBitmapLoader(DataSourceBitmapLoader.Builder(this).setDataSourceFactory(dataSource).build()))
            .setSessionActivity(openApp)
            .setCallback(Callback())
            .build()
        scope.launch {
            app.outputKind.collect { kind ->
                if (kind == PC) {
                    player.pause()
                    pc.startPolling()
                    session?.player = pcOrder
                    app.output.value = pc
                } else {
                    pc.stopPolling()
                    session?.player = phoneOrder
                    app.output.value = sequencer
                }
            }
        }
    }

    /** On the PC, previous and next are the desktop's own (it keeps the order and the history). */
    private class PcOrder(private val pc: PcPlayer) : ForwardingPlayer(pc) {
        override fun seekToPrevious() { pc.previous() }
        override fun seekToPreviousMediaItem() { pc.previous() }
        override fun seekToNext() { pc.next() }
        override fun seekToNextMediaItem() { pc.next() }

        override fun getAvailableCommands(): Player.Commands =
            super.getAvailableCommands().buildUpon()
                .addAll(Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM,
                    Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM)
                .build()

        override fun isCommandAvailable(command: Int) = availableCommands.contains(command)
    }

    /** Previous and next, from the app, the notification or a headset, ask the PC. */
    private class ServerOrder(player: Player, private val sequencer: Sequencer, private val app: VostighardApp) :
        ForwardingPlayer(player) {
        private val fader = Fader(player)

        override fun play() {
            if (app.fadePause.value) fader.play() else { fader.cancel(); super.play() }
        }

        override fun pause() {
            if (app.fadePause.value) fader.pause() else { fader.cancel(); super.pause() }
        }

        override fun setPlayWhenReady(playWhenReady: Boolean) = if (playWhenReady) play() else pause()

        override fun seekToPrevious() = sequencer.previous()
        override fun seekToPreviousMediaItem() = sequencer.previous()

        override fun seekToNext() {
            if (wrappedPlayer.hasNextMediaItem() || !sequencer.active) super.seekToNext() else sequencer.skip()
        }

        override fun seekToNextMediaItem() = seekToNext()

        override fun getAvailableCommands(): Player.Commands =
            super.getAvailableCommands().buildUpon()
                .addAll(Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM)
                .apply { if (sequencer.active) addAll(Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM) }
                .build()

        override fun isCommandAvailable(command: Int) = availableCommands.contains(command)
    }

    /** Songs are only loaded by the sequencer; other apps (Bluetooth, the lock screen) can
     *  play, pause and skip, but not load anything. */
    private class Callback : MediaSession.Callback {
        override fun onAddMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: List<MediaItem>,
        ): ListenableFuture<List<MediaItem>> = Futures.immediateFailedFuture(UnsupportedOperationException())
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        val player = session?.player
        if (player == null || !player.playWhenReady || player.mediaItemCount == 0) {
            stopSelf()
        }
    }

    override fun onDestroy() {
        val app = application as VostighardApp
        if (app.sequencer.value === sequencer) app.sequencer.value = null
        if (app.pc.value === pc) app.pc.value = null
        app.output.value = null
        sequencer?.release()
        pc?.release()
        scope.cancel()
        session?.release()
        exo?.release()
        session = null
        super.onDestroy()
    }
}

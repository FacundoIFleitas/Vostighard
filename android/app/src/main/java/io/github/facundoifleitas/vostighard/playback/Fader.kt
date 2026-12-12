package io.github.facundoifleitas.vostighard.playback

import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.media3.common.Player
import kotlin.math.cbrt
import kotlin.math.min

private const val FADE_IN_MS = 500L
private const val FADE_OUT_MS = 300L
private const val STEP_MS = 15L

/** Softens pausing and resuming, like the desktop: the volume goes down before pausing and up
 *  after resuming. It moves along a cubic curve (as mpv's does), which the ear hears as even. */
class Fader(private val player: Player) {
    private val handler = Handler(Looper.getMainLooper())
    private var step: Runnable? = null
    private var pausing = false

    init {
        player.addListener(object : Player.Listener {
            override fun onMediaItemTransition(item: androidx.media3.common.MediaItem?, reason: Int) {
                if (reason == Player.MEDIA_ITEM_TRANSITION_REASON_PLAYLIST_CHANGED ||
                    reason == Player.MEDIA_ITEM_TRANSITION_REASON_SEEK
                ) cancel()   // something new was started: it plays whole
            }
        })
    }

    fun play() {
        if (pausing) {
            pausing = false
            ramp(level(), 1f, FADE_IN_MS) {}
        } else if (!player.playWhenReady) {
            ramp(0f, 1f, FADE_IN_MS) {}
            player.play()
        }
    }

    fun pause() {
        if (pausing || !player.playWhenReady) return
        pausing = true
        ramp(level(), 0f, FADE_OUT_MS) {
            pausing = false
            player.pause()
            player.volume = 1f
        }
    }

    fun cancel() {
        step?.let(handler::removeCallbacks)
        step = null
        pausing = false
        player.volume = 1f
    }

    private fun level() = cbrt(player.volume)

    private fun ramp(from: Float, to: Float, ms: Long, done: () -> Unit) {
        step?.let(handler::removeCallbacks)
        val start = SystemClock.uptimeMillis()
        val next = object : Runnable {
            override fun run() {
                val t = min(1f, (SystemClock.uptimeMillis() - start).toFloat() / ms)
                val l = from + (to - from) * t
                player.volume = l * l * l
                if (t < 1f) {
                    handler.postDelayed(this, STEP_MS)
                } else {
                    step = null
                    done()
                }
            }
        }
        step = next
        player.volume = from * from * from
        handler.postDelayed(next, STEP_MS)
    }
}

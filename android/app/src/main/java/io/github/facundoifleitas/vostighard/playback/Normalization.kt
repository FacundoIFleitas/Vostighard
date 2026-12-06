package io.github.facundoifleitas.vostighard.playback

import android.content.Context
import android.os.Handler
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.Timeline
import androidx.media3.common.audio.AudioProcessor.AudioFormat
import androidx.media3.common.audio.BaseAudioProcessor
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.Renderer
import androidx.media3.exoplayer.RenderersFactory
import androidx.media3.exoplayer.audio.AudioRendererEventListener
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.audio.MediaCodecAudioRenderer
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector
import androidx.media3.exoplayer.source.MediaSource
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.pow

const val TRACK_GAIN_EXTRA = "track_gain"
const val ALBUM_GAIN_EXTRA = "album_gain"

val NORMALIZATION_MODES = listOf("off" to "Apagada", "track" to "Por tema", "album" to "Por álbum")

/** Track and album gains in dB, as measured by the PC (null: not measured). */
data class Gains(val track: Double?, val album: Double?)

/** Multiplies the samples by the gain of the track they belong to. The PC never boosts past a
 *  track's peak, so nothing clips. */
@OptIn(UnstableApi::class)
class GainProcessor : BaseAudioProcessor() {
    @Volatile var mode = "off"
    @Volatile var gains = Gains(null, null)

    private fun factor(): Float {
        val db = when (mode) {
            "track" -> gains.track
            "album" -> gains.album
            else -> null
        } ?: return 1f
        return 10.0.pow(db / 20).toFloat()
    }

    override fun onConfigure(inputAudioFormat: AudioFormat): AudioFormat =
        if (inputAudioFormat.encoding == C.ENCODING_PCM_16BIT || inputAudioFormat.encoding == C.ENCODING_PCM_FLOAT) {
            inputAudioFormat
        } else {
            AudioFormat.NOT_SET
        }

    override fun queueInput(inputBuffer: ByteBuffer) {
        val size = inputBuffer.remaining()
        if (size == 0) return
        val out = replaceOutputBuffer(size).order(ByteOrder.nativeOrder())
        val input = inputBuffer.order(ByteOrder.nativeOrder())
        val f = factor()
        if (f == 1f) {
            out.put(input)
        } else if (inputAudioFormat.encoding == C.ENCODING_PCM_16BIT) {
            while (input.hasRemaining()) {
                out.putShort((input.getShort() * f).toInt().coerceIn(-32768, 32767).toShort())
            }
        } else {
            while (input.hasRemaining()) out.putFloat(input.getFloat() * f)
        }
        out.flip()
    }
}

/** The audio renderer, telling the processor whose samples come next: the gain changes exactly
 *  where one track's audio ends and the next begins, so gapless playback stays seamless. */
@OptIn(UnstableApi::class)
private class GainRenderer(
    context: Context,
    handler: Handler,
    listener: AudioRendererEventListener,
    private val processor: GainProcessor,
) : MediaCodecAudioRenderer(
    context, MediaCodecSelector.DEFAULT, handler, listener,
    DefaultAudioSink.Builder(context).setAudioProcessors(arrayOf(processor)).build(),
) {
    private val pending = LinkedHashMap<Long, Gains>()

    override fun onStreamChanged(
        formats: Array<out Format>,
        startPositionUs: Long,
        offsetUs: Long,
        mediaPeriodId: MediaSource.MediaPeriodId,
    ) {
        pending[offsetUs] = gainsOf(mediaPeriodId)
        while (pending.size > 4) pending.remove(pending.keys.first())
        super.onStreamChanged(formats, startPositionUs, offsetUs, mediaPeriodId)
    }

    override fun onOutputStreamOffsetUsChanged(outputStreamOffsetUs: Long) {
        super.onOutputStreamOffsetUsChanged(outputStreamOffsetUs)
        pending[outputStreamOffsetUs]?.let { processor.gains = it }
    }

    private fun gainsOf(id: MediaSource.MediaPeriodId): Gains {
        val timeline = timeline
        if (timeline.isEmpty) return Gains(null, null)
        val period = timeline.getPeriodByUid(id.periodUid, Timeline.Period())
        val extras = timeline.getWindow(period.windowIndex, Timeline.Window()).mediaItem.mediaMetadata.extras
            ?: return Gains(null, null)
        fun read(key: String) = if (extras.containsKey(key)) extras.getDouble(key) else null
        return Gains(read(TRACK_GAIN_EXTRA), read(ALBUM_GAIN_EXTRA))
    }
}

/** Only audio: no video, subtitles or metadata renderers. */
@OptIn(UnstableApi::class)
fun gainRenderers(context: Context, processor: GainProcessor) =
    RenderersFactory { handler, _, audioListener, _, _ ->
        arrayOf<Renderer>(GainRenderer(context, handler, audioListener, processor))
    }

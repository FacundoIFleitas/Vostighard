package io.github.facundoifleitas.vostighard.playback

import androidx.media3.common.C
import androidx.media3.common.audio.AudioProcessor.AudioFormat
import org.junit.Assert.assertEquals
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class GainProcessorTest {
    private fun run(processor: GainProcessor, vararg samples: Short): List<Short> {
        val input = ByteBuffer.allocateDirect(samples.size * 2).order(ByteOrder.nativeOrder())
        samples.forEach { input.putShort(it) }
        input.flip()
        processor.queueInput(input)
        val out = processor.output.order(ByteOrder.nativeOrder())
        return List(out.remaining() / 2) { out.getShort() }
    }

    private fun processor() = GainProcessor().apply {
        configure(AudioFormat(44100, 2, C.ENCODING_PCM_16BIT))
        flush()
    }

    @Test
    fun appliesTheGainOfTheChosenMode() {
        val p = processor()
        p.gains = Gains(track = -6.0206, album = 0.0)
        assertEquals(listOf<Short>(1000, -1000), run(p, 1000, -1000))   // off
        p.mode = "track"
        assertEquals(listOf<Short>(500, -500), run(p, 1000, -1000))
        p.mode = "album"
        assertEquals(listOf<Short>(1000, -1000), run(p, 1000, -1000))
    }

    @Test
    fun unmeasuredTracksAreLeftAlone() {
        val p = processor()
        p.mode = "track"
        p.gains = Gains(null, null)
        assertEquals(listOf<Short>(1234), run(p, 1234))
    }

    @Test
    fun aBoostNeverWrapsAround() {
        val p = processor()
        p.mode = "track"
        p.gains = Gains(12.0, null)
        assertEquals(listOf<Short>(32767, -32768), run(p, 30000, -30000))
    }
}

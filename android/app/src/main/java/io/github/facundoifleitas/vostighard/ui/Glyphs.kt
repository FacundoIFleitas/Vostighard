package io.github.facundoifleitas.vostighard.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathBuilder
import androidx.compose.ui.graphics.vector.path
import androidx.compose.ui.unit.dp

private fun glyph(name: String, draw: PathBuilder.() -> Unit): ImageVector =
    ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f)
        .apply { path(fill = SolidColor(Color.Black), pathBuilder = draw) }
        .build()

private fun PathBuilder.dot(x: Float, y: Float) {
    moveTo(x, y - 2f)
    arcToRelative(2f, 2f, 0f, true, true, 0f, 4f)
    arcToRelative(2f, 2f, 0f, true, true, 0f, -4f)
    close()
}

object Glyphs {
    val Play = glyph("play") { moveTo(8f, 5f); lineTo(19f, 12f); lineTo(8f, 19f); close() }
    val Pause = glyph("pause") {
        moveTo(6f, 5f); lineTo(10f, 5f); lineTo(10f, 19f); lineTo(6f, 19f); close()
        moveTo(14f, 5f); lineTo(18f, 5f); lineTo(18f, 19f); lineTo(14f, 19f); close()
    }
    val Next = glyph("next") {
        moveTo(6f, 6f); lineTo(14.5f, 12f); lineTo(6f, 18f); close()
        moveTo(16f, 6f); lineTo(18f, 6f); lineTo(18f, 18f); lineTo(16f, 18f); close()
    }
    val Previous = glyph("previous") {
        moveTo(18f, 6f); lineTo(9.5f, 12f); lineTo(18f, 18f); close()
        moveTo(6f, 6f); lineTo(8f, 6f); lineTo(8f, 18f); lineTo(6f, 18f); close()
    }
    val Back = glyph("back") {
        moveTo(20f, 11f); lineTo(7.83f, 11f); lineTo(13.42f, 5.41f); lineTo(12f, 4f)
        lineTo(4f, 12f); lineTo(12f, 20f); lineTo(13.41f, 18.59f); lineTo(7.83f, 13f); lineTo(20f, 13f); close()
    }
    val More = glyph("more") { dot(12f, 6f); dot(12f, 12f); dot(12f, 18f) }
    val Search = glyph("search") {
        // a ring (outer circle minus inner circle) and a handle
        moveTo(10f, 3f)
        arcToRelative(7f, 7f, 0f, true, true, 0f, 14f)
        arcToRelative(7f, 7f, 0f, true, true, 0f, -14f)
        close()
        moveTo(10f, 5.2f)
        arcToRelative(4.8f, 4.8f, 0f, true, false, 0f, 9.6f)
        arcToRelative(4.8f, 4.8f, 0f, true, false, 0f, -9.6f)
        close()
        moveTo(14.6f, 16.2f); lineTo(16.2f, 14.6f); lineTo(21.4f, 19.8f); lineTo(19.8f, 21.4f); close()
    }
    val Queue = glyph("queue") {
        moveTo(3f, 5f); lineTo(16f, 5f); lineTo(16f, 7f); lineTo(3f, 7f); close()
        moveTo(3f, 10f); lineTo(16f, 10f); lineTo(16f, 12f); lineTo(3f, 12f); close()
        moveTo(3f, 15f); lineTo(11f, 15f); lineTo(11f, 17f); lineTo(3f, 17f); close()
        moveTo(14f, 14f); lineTo(21f, 17.5f); lineTo(14f, 21f); close()
    }
    val Library = glyph("library") {
        moveTo(4f, 4f); lineTo(7f, 4f); lineTo(7f, 20f); lineTo(4f, 20f); close()
        moveTo(9.5f, 4f); lineTo(12.5f, 4f); lineTo(12.5f, 20f); lineTo(9.5f, 20f); close()
        moveTo(15f, 5f); lineTo(17.9f, 4.2f); lineTo(21f, 19.2f); lineTo(18.1f, 20f); close()
    }
    val Collection = glyph("collection") {
        moveTo(7f, 3f); lineTo(17f, 3f); lineTo(17f, 5f); lineTo(7f, 5f); close()
        moveTo(5f, 7f); lineTo(19f, 7f); lineTo(19f, 9f); lineTo(5f, 9f); close()
        moveTo(3f, 11f); lineTo(21f, 11f); lineTo(21f, 21f); lineTo(3f, 21f); close()
    }
    val Output = glyph("output") {
        // a monitor: the frame (outer clockwise, inner counter-clockwise leaves the screen empty) and its stand
        moveTo(2f, 4f); lineTo(22f, 4f); lineTo(22f, 16f); lineTo(2f, 16f); close()
        moveTo(4f, 6f); lineTo(4f, 14f); lineTo(20f, 14f); lineTo(20f, 6f); close()
        moveTo(11f, 16f); lineTo(13f, 16f); lineTo(13f, 18.5f); lineTo(11f, 18.5f); close()
        moveTo(8f, 18.5f); lineTo(16f, 18.5f); lineTo(16f, 20.5f); lineTo(8f, 20.5f); close()
    }
}

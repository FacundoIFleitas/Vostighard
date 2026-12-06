package io.github.facundoifleitas.vostighard.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// The desktop app's colours (ui/style.py): muted orange on near black.
val Orange = Color(0xFFD9822B)
val Background = Color(0xFF16161A)
val Panel = Color(0xFF1C1C21)
val Raised = Color(0xFF26262D)
val TextColor = Color(0xFFE6E1D8)
val Muted = Color(0xFF8F8A80)
val CoverBack = Color(0xFF0F0F12)
val LinkColor = Color(0xFFC9A27A)

private val colors = darkColorScheme(
    primary = Orange,
    onPrimary = Background,
    secondary = Orange,
    onSecondary = Background,
    background = Background,
    onBackground = TextColor,
    surface = Background,
    onSurface = TextColor,
    surfaceVariant = Raised,
    onSurfaceVariant = Muted,
    surfaceContainer = Panel,
    surfaceContainerHigh = Raised,
    surfaceContainerHighest = Raised,
    outline = Muted,
)

@Composable
fun VostighardTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = colors, content = content)
}

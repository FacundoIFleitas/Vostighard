package io.github.facundoifleitas.vostighard.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.facundoifleitas.vostighard.playback.PC
import io.github.facundoifleitas.vostighard.playback.PHONE
import io.github.facundoifleitas.vostighard.playback.PcPlayer
import io.github.facundoifleitas.vostighard.playback.PcStatus

/** The header button that chooses where the music sounds; orange while it is the PC. */
@Composable
fun OutputButton() {
    val kind by app().outputKind.collectAsStateWithLifecycle()
    val guest by app().guest.collectAsStateWithLifecycle()
    var open by remember { mutableStateOf(false) }
    if (guest) return
    IconButton(onClick = { open = true }) {
        Icon(Glyphs.Output, contentDescription = "Dónde suena", tint = if (kind == PC) Orange else TextColor)
    }
    if (open) OutputDialog { open = false }
}

@Composable
private fun OutputDialog(onDismiss: () -> Unit) {
    val app = app()
    val kind by app.outputKind.collectAsStateWithLifecycle()
    val pc by app.pc.collectAsStateWithLifecycle()
    LaunchedEffect(pc) { pc?.check() }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("¿Dónde suena?") },
        text = {
            Column {
                Choice("Este celular", kind == PHONE) { app.setOutputKind(PHONE) }
                Choice("La PC", kind == PC) { app.setOutputKind(PC) }
                pc?.let { PcStatusLine(it) }
                HandoffButton(kind, pc, onDismiss)
                Spacer(Modifier.height(8.dp))
                Text(
                    "Con la PC elegida, el celular es un control remoto: lo que reproducís suena en Vostighard de la computadora, y la notificación y los botones de volumen del celular la manejan.",
                    color = Muted, style = MaterialTheme.typography.bodySmall,
                )
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Listo") } },
    )
}

/** Takes what sounds on one side to the other: same tracks, mode, queue and second. */
@Composable
private fun HandoffButton(kind: String, pc: PcPlayer?, onDone: () -> Unit) {
    val app = app()
    val sequencer by app.sequencer.collectAsStateWithLifecycle()
    val pcStatus = pc?.status?.collectAsStateWithLifecycle()?.value
    val seq = sequencer ?: return
    if (pc == null) return
    if (kind == PHONE && seq.active) {
        TextButton(onClick = {
            val (position, playing) = seq.handoffPoint
            pc.takeFromPhone(position, playing)
            onDone()
        }) { Text("Pasar lo que suena a la PC") }
    } else if (kind == PC && (pcStatus as? PcStatus.Open)?.state?.track != null) {
        TextButton(onClick = {
            seq.takeFromPc()
            onDone()
        }) { Text("Pasar lo que suena a este celular") }
    }
}

@Composable
private fun Choice(label: String, selected: Boolean, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick), verticalAlignment = Alignment.CenterVertically) {
        RadioButton(selected = selected, onClick = onClick, colors = RadioButtonDefaults.colors(selectedColor = Orange))
        Text(label)
    }
}

@Composable
private fun PcStatusLine(pc: PcPlayer) {
    val status by pc.status.collectAsStateWithLifecycle()
    val text = when (val s = status) {
        PcStatus.Unknown -> "Buscando la PC…"
        PcStatus.Opening -> "Abriendo Vostighard en la PC…"
        PcStatus.Closed -> "Vostighard está cerrado en la PC."
        PcStatus.Unreachable -> "No se puede conectar con la PC."
        is PcStatus.Open -> s.state.track?.let { "En la PC: ${it.title} · ${it.artist}" } ?: "Vostighard está abierto en la PC."
    }
    Row(Modifier.fillMaxWidth().padding(start = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(text, color = Muted, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
        if (status == PcStatus.Closed) TextButton(onClick = { pc.open() }) { Text("Abrir") }
    }
}

/** On the PC: its volume (the system's, which on a USB card is the hardware's, while
 *  bit-perfect is on; otherwise the app's) and the bit-perfect switch. */
@Composable
fun PcControls(pc: PcPlayer) {
    val status by pc.status.collectAsStateWithLifecycle()
    val state = (status as? PcStatus.Open)?.state ?: return
    var dragging by remember { mutableStateOf(false) }
    var value by remember { mutableFloatStateOf(0f) }
    LaunchedEffect(state.volume) { if (!dragging) value = (state.volume ?: 0).toFloat() }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text("${if (state.bitPerfect) "Volumen del sistema" else "Volumen de la app"}: ${value.toInt()}",
            color = Muted, style = MaterialTheme.typography.bodySmall)
        Slider(
            value, { dragging = true; value = it },
            onValueChangeFinished = { pc.setVolume(value.toInt()); dragging = false },
            valueRange = 0f..100f, enabled = state.volume != null,
            colors = SliderDefaults.colors(thumbColor = Orange, activeTrackColor = Orange, inactiveTrackColor = Raised),
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Bit-perfect")
                Text(
                    if (state.bitPerfect) "La PC manda la señal sin tocar; el volumen es el de la placa."
                    else "El volumen lo baja la app de la PC.",
                    color = Muted, style = MaterialTheme.typography.bodySmall,
                )
            }
            Switch(
                checked = state.bitPerfect, onCheckedChange = { pc.setBitPerfect(it) },
                colors = SwitchDefaults.colors(checkedTrackColor = Orange, checkedThumbColor = Background),
            )
        }
    }
}

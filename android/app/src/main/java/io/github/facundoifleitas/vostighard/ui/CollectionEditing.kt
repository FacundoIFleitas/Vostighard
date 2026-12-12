package io.github.facundoifleitas.vostighard.ui

import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.facundoifleitas.vostighard.VostighardApp
import io.github.facundoifleitas.vostighard.data.AddCheck
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.data.NotPairedException
import io.github.facundoifleitas.vostighard.data.RefusedException
import io.github.facundoifleitas.vostighard.data.SourceRef
import kotlinx.coroutines.launch
import java.io.IOException
import kotlin.coroutines.cancellation.CancellationException

private sealed interface Step {
    data object Pick : Step
    data object Naming : Step
    data class Asking(val id: Long, val name: String, val check: AddCheck) : Step
}

/** "A una colección" next to Reproducir on an album or artist. */
@Composable
fun AddToCollectionButton(ref: SourceRef, what: String) {
    var open by remember { mutableStateOf(false) }
    val guest by app().guest.collectAsStateWithLifecycle()
    if (guest) return
    OutlinedButton(onClick = { open = true }) { Text("A una colección") }
    if (open) AddToCollectionDialog(listOf(ref), what) { open = false }
}

/** Chooses a collection (or makes a new one) and adds refs; if part of it is already there,
 *  asks like the PC: add everything, leave out what is there, or cancel. */
@Composable
fun AddToCollectionDialog(refs: List<SourceRef>, what: String, onDismiss: () -> Unit) {
    val app = app()
    val api = LocalApi.current
    var step by remember { mutableStateOf<Step>(Step.Pick) }
    var busy by remember { mutableStateOf(false) }

    fun choose(id: Long, name: String) {
        busy = true
        app.scope.launch {
            val check = guarded(app) { api.checkAdding(id, refs) }
            busy = false
            when {
                check == null -> onDismiss()
                check.already == 0 && check.sameName == 0 -> {
                    onDismiss()
                    add(app, api, id, refs, skipRepeated = false)
                }
                else -> step = Step.Asking(id, name, check)
            }
        }
    }

    when (val s = step) {
        Step.Pick -> AlertDialog(
            onDismissRequest = onDismiss,
            title = { Text("Agregar a una colección") },
            text = {
                Column {
                    Text(what, color = Muted, maxLines = 2, overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(bottom = 8.dp))
                    Loaded(Unit, { api.collections() }) { collections ->
                        LazyColumn(Modifier.heightIn(max = 360.dp)) {
                            items(collections, key = { it.id }) { c ->
                                Text(
                                    c.name, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.fillMaxWidth().clickable(enabled = !busy) { choose(c.id, c.name) }
                                        .padding(vertical = 12.dp),
                                )
                            }
                            item {
                                Text(
                                    "+ Nueva colección", color = Orange,
                                    modifier = Modifier.fillMaxWidth().clickable(enabled = !busy) { step = Step.Naming }
                                        .padding(vertical = 12.dp),
                                )
                            }
                        }
                    }
                }
            },
            confirmButton = {},
            dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
        )

        Step.Naming -> {
            var name by remember { mutableStateOf("") }
            AlertDialog(
                onDismissRequest = onDismiss,
                title = { Text("Nueva colección") },
                text = {
                    OutlinedTextField(
                        value = name, onValueChange = { name = it.take(100) }, singleLine = true,
                        placeholder = { Text("Nombre") },
                        colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Orange, cursorColor = Orange),
                    )
                },
                confirmButton = {
                    TextButton(enabled = name.isNotBlank() && !busy, onClick = {
                        busy = true
                        app.scope.launch {
                            val created = guarded(app) { api.createCollection(name.trim()) }
                            onDismiss()
                            if (created != null) add(app, api, created.id, refs, skipRepeated = false)
                        }
                    }) { Text("Crear y agregar") }
                },
                dismissButton = { TextButton(onClick = { step = Step.Pick }) { Text("Volver") } },
            )
        }

        is Step.Asking -> {
            val c = s.check
            val onlyRepeats = c.already == c.adding && c.sameName == 0
            AlertDialog(
                onDismissRequest = onDismiss,
                title = { Text("Ya está en la colección") },
                text = {
                    Text(
                        when {
                            onlyRepeats && c.direct ->
                                "Ya está en «${s.name}» tal cual, así que la colección queda igual: un tema nunca suena dos veces."
                            onlyRepeats ->
                                "Ya está en «${s.name}», dentro de otro artista o disco. Agregado por separado, sigue en la colección aunque después quites lo que lo contiene."
                            c.already > 0 ->
                                "«${s.name}» ya tiene ${c.already} de los ${plural(c.adding, "tema", "temas")} que querés agregar."
                            else ->
                                "«${s.name}» ya tiene ${plural(c.sameName, "tema", "temas")} con el mismo nombre, de otro disco."
                        }
                    )
                },
                confirmButton = {
                    Column {
                        TextButton(onClick = { onDismiss(); app.scope.launch { add(app, api, s.id, refs, false) } }) {
                            Text(if (onlyRepeats) "Agregar igual" else "Agregar todo")
                        }
                        if (!onlyRepeats) {
                            TextButton(onClick = {
                                onDismiss()
                                if (c.nothingNew) app.notify("No se agregó nada: ya estaba todo en «${s.name}»")
                                else app.scope.launch { add(app, api, s.id, refs, true) }
                            }) { Text("Omitir los que ya están") }
                        }
                        TextButton(onClick = onDismiss) { Text("Cancelar") }
                    }
                },
            )
        }
    }
}

private suspend fun add(app: VostighardApp, api: Api, id: Long, refs: List<SourceRef>, skipRepeated: Boolean) {
    val result = guarded(app) { api.addToCollection(id, refs, skipRepeated) } ?: return
    app.collectionEdits.value++
    app.notify(
        if (result.added > 0) "${plural(result.added, "tema agregado", "temas agregados")} a «${result.name}»"
        else "Agregado a «${result.name}» (los temas ya estaban)"
    )
}

/** Takes something added to a collection out of it (or leaves it excluded, if it is still
 *  there through its artist or album). */
fun takeOut(app: VostighardApp, api: Api, collectionId: Long, ref: SourceRef, what: String) {
    app.scope.launch {
        val result = guarded(app) { api.takeOut(collectionId, ref) } ?: return@launch
        app.collectionEdits.value++
        app.notify("$what: fuera de «${result.name}»")
    }
}

/** Brings back an album or track taken out from inside an artist or album. */
fun includeBack(app: VostighardApp, api: Api, collectionId: Long, ref: SourceRef, what: String) {
    app.scope.launch {
        val result = guarded(app) { api.include(collectionId, ref) } ?: return@launch
        app.collectionEdits.value++
        app.notify("$what: de nuevo en «${result.name}»")
    }
}

private suspend fun <T> guarded(app: VostighardApp, call: suspend () -> T): T? = try {
    call()
} catch (e: CancellationException) {
    throw e
} catch (e: NotPairedException) {
    app.notify("La PC ya no reconoce este celular")
    null
} catch (e: RefusedException) {
    app.notify(e.message ?: "La PC rechazó el pedido")
    null
} catch (e: IOException) {
    app.notify("No se puede conectar con la PC")
    null
}

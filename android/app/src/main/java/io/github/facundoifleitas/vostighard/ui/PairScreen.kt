package io.github.facundoifleitas.vostighard.ui

import android.content.Context
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import io.github.facundoifleitas.vostighard.R
import io.github.facundoifleitas.vostighard.VostighardApp
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.data.NotPairedException
import io.github.facundoifleitas.vostighard.data.parsePairing
import kotlinx.coroutines.launch
import kotlinx.coroutines.tasks.await
import java.io.IOException
import kotlin.coroutines.cancellation.CancellationException

@Composable
fun PairScreen() {
    val app = app()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var message by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    Column(
        Modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Image(painterResource(R.drawable.ic_launcher_foreground), contentDescription = null, modifier = Modifier.size(160.dp))
        Text("Vostighard", style = MaterialTheme.typography.headlineMedium)
        Text(
            "Para escuchar tu música, vinculá este celular con la PC. En la PC, desde la carpeta de Vostighard, corré:",
            textAlign = TextAlign.Center, color = Muted,
        )
        Text(
            "python -m server pair \"Celular\"",
            fontFamily = FontFamily.Monospace,
            modifier = Modifier.background(Raised, RoundedCornerShape(6.dp)).padding(horizontal = 12.dp, vertical = 8.dp),
        )
        Text("y escaneá el código que aparece.", textAlign = TextAlign.Center, color = Muted)
        Button(enabled = !busy, onClick = {
            scope.launch {
                busy = true
                message = pair(context, app)
                busy = false
            }
        }) { Text(if (busy) "Conectando..." else "Escanear código") }
        message?.let { Text(it, color = Orange, textAlign = TextAlign.Center) }
    }
}

/** Scans the QR, checks it with the PC and saves it. Returns an error message, or null. */
private suspend fun pair(context: Context, app: VostighardApp): String? {
    val options = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
    val raw = try {
        GmsBarcodeScanning.getClient(context, options).startScan().await().rawValue
    } catch (e: CancellationException) {
        return null   // the user closed the scanner
    } catch (e: Exception) {
        return "No se pudo abrir el lector de códigos (${e.message})."
    }
    val server = raw?.let(::parsePairing) ?: return "Ese código no es de Vostighard."
    return try {
        Api(server, app.http).me()
        app.pairing.save(server)
        null
    } catch (e: NotPairedException) {
        "La PC no reconoce ese código: generá uno nuevo."
    } catch (e: IOException) {
        "No se pudo conectar con la PC. ¿Está Tailscale activo en el celular?"
    }
}

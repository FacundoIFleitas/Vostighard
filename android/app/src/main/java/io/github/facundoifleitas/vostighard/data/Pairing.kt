package io.github.facundoifleitas.vostighard.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.content.edit
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl.Companion.toHttpUrl
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class Server(val url: String, val token: String) {
    val host: String get() = url.toHttpUrl().host
}

/** The paired PC. The key is kept encrypted with a key that never leaves the phone's keystore. */
class Pairing(context: Context) {
    private val prefs = context.getSharedPreferences("pairing", Context.MODE_PRIVATE)
    private val state = MutableStateFlow(load())
    val current: StateFlow<Server?> = state

    private fun load(): Server? {
        val url = prefs.getString("url", null) ?: return null
        val sealed = prefs.getString("token", null) ?: return null
        val token = runCatching { Vault.open(sealed) }.getOrNull() ?: return null
        return Server(url, token)
    }

    fun save(server: Server) {
        prefs.edit {
            putString("url", server.url)
            putString("token", Vault.seal(server.token))
        }
        state.value = server
    }

    fun forget() {
        prefs.edit { clear() }
        state.value = null
    }
}

private object Vault {
    private const val ALIAS = "vostighard-pairing"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val IV_BYTES = 12

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return generator.generateKey()
    }

    fun seal(text: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, key())
        return Base64.encodeToString(cipher.iv + cipher.doFinal(text.toByteArray()), Base64.NO_WRAP)
    }

    fun open(sealed: String): String {
        val data = Base64.decode(sealed, Base64.NO_WRAP)
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, data, 0, IV_BYTES))
        return String(cipher.doFinal(data, IV_BYTES, data.size - IV_BYTES))
    }
}

/** The QR from `python -m server pair`: {"url": "https://<pc>.<tailnet>.ts.net", "token": "..."}.
 *  Only HTTPS addresses inside Tailscale are accepted. */
fun parsePairing(raw: String): Server? = runCatching {
    val fields = Json.parseToJsonElement(raw).jsonObject
    val url = fields.getValue("url").jsonPrimitive.content.trimEnd('/')
    val token = fields.getValue("token").jsonPrimitive.content
    val parsed = url.toHttpUrl()
    require(parsed.scheme == "https" && parsed.host.endsWith(".ts.net") && token.length >= 32)
    Server(url, token)
}.getOrNull()

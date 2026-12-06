package io.github.facundoifleitas.vostighard.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PairingTest {
    private val token = "a".repeat(43)

    @Test
    fun acceptsTheCodeFromTheServer() {
        val server = parsePairing("""{"url": "https://pc.tail794be7.ts.net/", "token": "$token"}""")
        assertEquals(Server("https://pc.tail794be7.ts.net", token), server)
        assertEquals("pc.tail794be7.ts.net", server!!.host)
    }

    @Test
    fun rejectsAnythingOutsideTailscaleOrWithoutHttps() {
        assertNull(parsePairing("""{"url": "http://pc.tail794be7.ts.net", "token": "$token"}"""))
        assertNull(parsePairing("""{"url": "https://ejemplo.com", "token": "$token"}"""))
        assertNull(parsePairing("""{"url": "https://ts.net.ejemplo.com", "token": "$token"}"""))
    }

    @Test
    fun rejectsBrokenCodes() {
        assertNull(parsePairing("hola"))
        assertNull(parsePairing("""{"url": "https://pc.tail794be7.ts.net"}"""))
        assertNull(parsePairing("""{"url": "https://pc.tail794be7.ts.net", "token": "corta"}"""))
    }
}

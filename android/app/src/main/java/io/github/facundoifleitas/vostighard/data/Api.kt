package io.github.facundoifleitas.vostighard.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import java.io.IOException

class NotPairedException : IOException("Dispositivo no vinculado")

/** The PC has no session for this phone (nothing started yet, or the server restarted). */
class NoSessionException : IOException("No hay nada sonando")

/** The PC refused the request; message is its explanation, in Spanish. */
class RefusedException(message: String) : IOException(message)

/** Vostighard is closed on the PC (it can be opened from the phone). */
class PcClosedException : IOException("La PC no tiene Vostighard abierto")

@Serializable
data class Me(val device: String, val guest: Boolean = false)

@Serializable
data class Folder(val id: Long, val name: String)

@Serializable
data class Artist(
    val id: Long,
    val name: String,
    @SerialName("folder_id") val folderId: Long? = null,
    val albums: Int = 0,
)

@Serializable
data class Library(val folders: List<Folder>, val artists: List<Artist>)

@Serializable
data class Album(
    val id: Long,
    val title: String,
    val year: Int? = null,
    @SerialName("artist_id") val artistId: Long? = null,
    val artist: String? = null,
)

@Serializable
data class ArtistDetail(val id: Long, val name: String, val albums: List<Album>)

@Serializable
data class Track(
    val id: Long,
    val title: String,
    val duration: Double? = null,
    @SerialName("album_id") val albumId: Long,
    val album: String,
    val year: Int? = null,
    @SerialName("artist_id") val artistId: Long,
    val artist: String,
    val format: String = "",
    @SerialName("track_gain") val trackGain: Double? = null,
    @SerialName("album_gain") val albumGain: Double? = null,
)

@Serializable
data class AlbumDetail(
    val id: Long,
    val title: String,
    val year: Int? = null,
    @SerialName("artist_id") val artistId: Long,
    val artist: String,
    val tracks: List<Track>,
)

@Serializable
data class CollectionSummary(val id: Long, val name: String, val tracks: Int)

@Serializable
data class NamedArtist(val id: Long, val name: String)

@Serializable
data class CollectionDetail(
    val id: Long,
    val name: String,
    val artists: List<NamedArtist>,
    val albums: List<Album>,
    val tracks: List<Track>,
    val excluded: List<SourceRef> = emptyList(),
)

@Serializable
data class SessionState(val current: Track? = null, val next: Track? = null, val mode: String, val queued: Int = 0)

@Serializable
data class SearchResults(val artists: List<NamedArtist>, val albums: List<Album>, val tracks: List<Track>)

/** A row of the queue: a header text, or a track with its state (past, current, next, queued). */
@Serializable
data class QueueRow(val header: String? = null, val track: Track? = null, val state: String? = null)

/** What the desktop app is playing, for the phone's remote control. */
@Serializable
data class PcState(
    val track: Track? = null,
    val position: Double = 0.0,
    val duration: Double = 0.0,
    val paused: Boolean = true,
    val mode: String = "decay",
    @SerialName("collection_id") val collectionId: Long? = null,
    val queued: Int = 0,
    @SerialName("has_next") val hasNext: Boolean = false,
    @SerialName("bit_perfect") val bitPerfect: Boolean = false,
    val volume: Int? = null,
)

@Serializable
data class SourceRef(val kind: String, val id: Long)

/** What the PC was playing, now in this phone's session. */
@Serializable
data class Handoff(val session: SessionState, val position: Double, val playing: Boolean, val source: SourceRef)

/** What adding to a collection would repeat, to ask first like the PC does. */
@Serializable
data class AddCheck(
    val adding: Int,
    val already: Int,
    @SerialName("same_name") val sameName: Int,
    val direct: Boolean,
    @SerialName("nothing_new") val nothingNew: Boolean,
)

@Serializable
data class Added(val added: Int = 0, val name: String)

@Serializable
data class NamedCollection(val id: Long, val name: String)

@Serializable
data class Played(val track: Track, val plays: Int)

@Serializable
private data class Refusal(val detail: String = "")

private val json = Json { ignoreUnknownKeys = true }

/** Adds the pairing key, but only to HTTPS requests for the paired PC. */
class AuthInterceptor(private val pairing: Pairing) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        val server = pairing.current.value
        if (server == null || request.header("Authorization") != null || !request.isHttps ||
            request.url.host != server.host
        ) {
            return chain.proceed(request)
        }
        return chain.proceed(request.newBuilder().header("Authorization", "Bearer ${server.token}").build())
    }
}

class Api(private val server: Server, private val http: OkHttpClient) {
    private val base = "${server.url}/api/v1"

    suspend fun me(): Me = get("me")
    suspend fun library(): Library = get("library")
    suspend fun artist(id: Long): ArtistDetail = get("artists/$id")
    suspend fun album(id: Long): AlbumDetail = get("albums/$id")
    suspend fun collections(): List<CollectionSummary> = get("collections")
    suspend fun collection(id: Long): CollectionDetail = get("collections/$id")

    suspend fun createCollection(name: String): NamedCollection = post("collections", buildJsonObject { put("name", name) })
    suspend fun checkAdding(collectionId: Long, refs: List<SourceRef>): AddCheck =
        post("collections/$collectionId/check", buildJsonObject { put("refs", refsJson(refs)) })
    suspend fun addToCollection(collectionId: Long, refs: List<SourceRef>, skipRepeated: Boolean): Added =
        post("collections/$collectionId/add", buildJsonObject {
            put("refs", refsJson(refs))
            put("skip_repeated", skipRepeated)
        })
    suspend fun takeOut(collectionId: Long, ref: SourceRef): Added = post("collections/$collectionId/take_out", buildJsonObject {
        put("kind", ref.kind)
        put("id", ref.id)
    })
    suspend fun include(collectionId: Long, ref: SourceRef): Added = post("collections/$collectionId/include", buildJsonObject {
        put("kind", ref.kind)
        put("id", ref.id)
    })
    suspend fun mostPlayed(): List<Played> = get("most_played")

    private fun refsJson(refs: List<SourceRef>) = JsonArray(refs.map {
        buildJsonObject {
            put("kind", it.kind)
            put("id", it.id)
        }
    })

    suspend fun start(kind: String, id: Long, mode: String, trackId: Long?): SessionState = post("session", buildJsonObject {
        put("kind", kind)
        put("id", id)
        put("mode", mode)
        trackId?.let { put("track_id", it) }
    })
    suspend fun search(query: String): SearchResults =
        call(Request.Builder().url("$base/search".toHttpUrl().newBuilder().addQueryParameter("q", query).build()))
    suspend fun queueView(): List<QueueRow> = get("session/queue")
    suspend fun jump(trackId: Long): SessionState = post("session/jump", buildJsonObject { put("track_id", trackId) })
    suspend fun dequeue(trackId: Long): SessionState = post("session/dequeue", buildJsonObject { put("track_id", trackId) })
    suspend fun next(): SessionState = post("session/next")
    suspend fun previous(): SessionState = post("session/previous")
    suspend fun mode(mode: String): SessionState = post("session/mode", buildJsonObject { put("mode", mode) })
    suspend fun queue(trackIds: List<Long>, playNext: Boolean): SessionState = post("session/queue", buildJsonObject {
        put("track_ids", JsonArray(trackIds.map { JsonPrimitive(it) }))
        put("next", playNext)
    })
    suspend fun listened(trackId: Long) {
        post<JsonObject>("session/listened", buildJsonObject { put("track_id", trackId) })
    }

    suspend fun pc(): PcState = get("remote")
    suspend fun openPc() {
        post<JsonObject>("remote/open")
    }
    suspend fun pcPlay(kind: String, id: Long, mode: String?, trackId: Long?): PcState = post("remote/play", buildJsonObject {
        put("kind", kind)
        put("id", id)
        mode?.let { put("mode", it) }
        trackId?.let { put("track_id", it) }
    })
    /** toggle, pause, resume, next or previous. */
    suspend fun pcCommand(name: String): PcState = post("remote/$name")
    suspend fun pcSeek(seconds: Double): PcState = post("remote/seek", buildJsonObject { put("seconds", seconds) })
    suspend fun pcMode(mode: String): PcState = post("remote/mode", buildJsonObject { put("mode", mode) })
    suspend fun pcQueue(trackIds: List<Long>, playNext: Boolean): PcState = post("remote/queue", buildJsonObject {
        put("track_ids", JsonArray(trackIds.map { JsonPrimitive(it) }))
        put("next", playNext)
    })
    suspend fun pcQueueView(): List<QueueRow> = get("remote/queue")
    suspend fun pcJump(trackId: Long): PcState = post("remote/jump", buildJsonObject { put("track_id", trackId) })
    suspend fun pcDequeue(trackId: Long): PcState = post("remote/dequeue", buildJsonObject { put("track_id", trackId) })
    suspend fun pcVolume(value: Int): PcState = post("remote/volume", buildJsonObject { put("value", value) })
    suspend fun pcBitPerfect(on: Boolean): PcState = post("remote/bit_perfect", buildJsonObject { put("on", on) })

    suspend fun handoffToPc(position: Double, playing: Boolean): PcState = post("handoff/to_pc", buildJsonObject {
        put("position", position)
        put("playing", playing)
    })
    suspend fun handoffToPhone(): Handoff = post("handoff/to_phone")

    fun cover(kind: String, id: Long, size: Int = 320) = "$base/covers/$kind/$id?size=$size"
    fun stream(trackId: Long) = "$base/tracks/$trackId/stream"

    private suspend inline fun <reified T> get(path: String): T = call(Request.Builder().url("$base/$path"))

    private suspend inline fun <reified T> post(path: String, body: JsonObject = JsonObject(emptyMap())): T =
        call(Request.Builder().url("$base/$path").post(body.toString().toRequestBody(JSON)))

    private suspend inline fun <reified T> call(builder: Request.Builder): T = withContext(Dispatchers.IO) {
        val request = builder.header("Authorization", "Bearer ${server.token}").build()
        http.newCall(request).execute().use { response ->
            val text = response.body.string()
            when {
                response.code == 401 -> throw NotPairedException()
                response.code == 404 && request.url.encodedPath.contains("/session") -> throw NoSessionException()
                response.code == 503 -> throw PcClosedException()
                response.code == 400 -> throw RefusedException(
                    runCatching { json.decodeFromString<Refusal>(text).detail }.getOrDefault("La PC rechazó el pedido"))
                !response.isSuccessful -> throw IOException("HTTP ${response.code}")
            }
            json.decodeFromString<T>(text)
        }
    }

    private companion object {
        val JSON = "application/json".toMediaType()
    }
}

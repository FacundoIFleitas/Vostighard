package io.github.facundoifleitas.vostighard.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import java.io.IOException

class NotPairedException : IOException("Dispositivo no vinculado")

@Serializable
data class Me(val device: String)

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

    fun cover(kind: String, id: Long, size: Int = 320) = "$base/covers/$kind/$id?size=$size"
    fun stream(trackId: Long) = "$base/tracks/$trackId/stream"

    private suspend inline fun <reified T> get(path: String): T = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url("$base/$path")
            .header("Authorization", "Bearer ${server.token}")
            .build()
        http.newCall(request).execute().use { response ->
            if (response.code == 401) throw NotPairedException()
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
            json.decodeFromString<T>(response.body.string())
        }
    }
}

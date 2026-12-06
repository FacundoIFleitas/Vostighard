package io.github.facundoifleitas.vostighard.playback

import android.os.Bundle
import androidx.core.net.toUri
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.data.Track

const val FORMAT_EXTRA = "format"

fun Track.toMediaItem(api: Api): MediaItem {
    val uri = api.stream(id).toUri()
    return MediaItem.Builder()
        .setMediaId(id.toString())
        .setUri(uri)
        .setRequestMetadata(MediaItem.RequestMetadata.Builder().setMediaUri(uri).build())
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(title)
                .setArtist(artist)
                .setAlbumTitle(album)
                .setArtworkUri(api.cover("album", albumId, 640).toUri())
                .setDurationMs(duration?.let { (it * 1000).toLong() })
                .setExtras(Bundle().apply {
                    putString(FORMAT_EXTRA, format.uppercase())
                    trackGain?.let { putDouble(TRACK_GAIN_EXTRA, it) }
                    albumGain?.let { putDouble(ALBUM_GAIN_EXTRA, it) }
                })
                .build()
        )
        .build()
}

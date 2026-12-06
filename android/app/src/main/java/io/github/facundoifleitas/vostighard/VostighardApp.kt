package io.github.facundoifleitas.vostighard

import android.app.Application
import coil3.ImageLoader
import coil3.PlatformContext
import coil3.SingletonImageLoader
import coil3.network.okhttp.OkHttpNetworkFetcherFactory
import coil3.request.crossfade
import io.github.facundoifleitas.vostighard.data.AuthInterceptor
import io.github.facundoifleitas.vostighard.data.Pairing
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class VostighardApp : Application(), SingletonImageLoader.Factory {
    lateinit var pairing: Pairing
        private set

    /** One client for the API, the covers and the audio: it adds the key only for the paired PC. */
    val http: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .addInterceptor(AuthInterceptor(pairing))
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .build()
    }

    override fun onCreate() {
        super.onCreate()
        pairing = Pairing(this)
    }

    override fun newImageLoader(context: PlatformContext): ImageLoader =
        ImageLoader.Builder(context)
            .components { add(OkHttpNetworkFetcherFactory(callFactory = { http })) }
            .crossfade(true)
            .build()
}

package io.github.facundoifleitas.vostighard

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.ui.AlbumScreen
import io.github.facundoifleitas.vostighard.ui.ArtistScreen
import io.github.facundoifleitas.vostighard.ui.Background
import io.github.facundoifleitas.vostighard.ui.FolderScreen
import io.github.facundoifleitas.vostighard.ui.LibraryScreen
import io.github.facundoifleitas.vostighard.ui.LocalApi
import io.github.facundoifleitas.vostighard.ui.MiniPlayer
import io.github.facundoifleitas.vostighard.ui.NowPlayingScreen
import io.github.facundoifleitas.vostighard.ui.PairScreen
import io.github.facundoifleitas.vostighard.ui.VostighardTheme
import io.github.facundoifleitas.vostighard.ui.app
import io.github.facundoifleitas.vostighard.ui.rememberPlayerState
import kotlinx.serialization.Serializable

@Serializable object LibraryRoute
@Serializable data class FolderRoute(val id: Long, val name: String)
@Serializable data class ArtistRoute(val id: Long)
@Serializable data class AlbumRoute(val id: Long)
@Serializable object NowPlayingRoute

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            VostighardTheme {
                Surface(Modifier.fillMaxSize(), color = Background) { Root() }
            }
        }
    }
}

@Composable
private fun Root() {
    val app = app()
    val server by app.pairing.current.collectAsStateWithLifecycle()
    val paired = server
    if (paired == null) {
        Surface(Modifier.fillMaxSize().safeDrawingPadding(), color = Background) { PairScreen() }
        return
    }
    val api = remember(paired) { Api(paired, app.http) }
    CompositionLocalProvider(LocalApi provides api) { Main() }
}

@Composable
private fun Main() {
    val app = app()
    val nav = rememberNavController()
    val player = rememberPlayerState()
    val entry by nav.currentBackStackEntryAsState()
    val onNowPlaying = entry?.destination?.hasRoute<NowPlayingRoute>() == true
    Scaffold(
        containerColor = Background,
        bottomBar = {
            if (player != null && !onNowPlaying) {
                MiniPlayer(player) { nav.navigate(NowPlayingRoute) { launchSingleTop = true } }
            }
        },
    ) { padding ->
        NavHost(nav, startDestination = LibraryRoute, modifier = Modifier.padding(padding)) {
            composable<LibraryRoute> {
                LibraryScreen(
                    onFolder = { nav.navigate(FolderRoute(it.id, it.name)) },
                    onArtist = { nav.navigate(ArtistRoute(it)) },
                    onUnpair = {
                        player?.stop()
                        app.pairing.forget()
                    },
                )
            }
            composable<FolderRoute> {
                val route = it.toRoute<FolderRoute>()
                FolderScreen(route.id, route.name, onBack = { nav.popBackStack() }, onArtist = { id -> nav.navigate(ArtistRoute(id)) })
            }
            composable<ArtistRoute> {
                ArtistScreen(it.toRoute<ArtistRoute>().id, onBack = { nav.popBackStack() }, onAlbum = { id -> nav.navigate(AlbumRoute(id)) })
            }
            composable<AlbumRoute> {
                AlbumScreen(it.toRoute<AlbumRoute>().id, player, onBack = { nav.popBackStack() },
                    onArtist = { id -> nav.navigate(ArtistRoute(id)) })
            }
            composable<NowPlayingRoute> { NowPlayingScreen(player, onBack = { nav.popBackStack() }) }
        }
    }
}

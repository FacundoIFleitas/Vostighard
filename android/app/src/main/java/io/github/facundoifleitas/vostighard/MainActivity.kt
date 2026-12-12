package io.github.facundoifleitas.vostighard

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.ui.AlbumScreen
import io.github.facundoifleitas.vostighard.ui.ArtistScreen
import io.github.facundoifleitas.vostighard.ui.Background
import io.github.facundoifleitas.vostighard.ui.CollectionScreen
import io.github.facundoifleitas.vostighard.ui.CollectionsScreen
import io.github.facundoifleitas.vostighard.ui.FolderScreen
import io.github.facundoifleitas.vostighard.ui.Glyphs
import io.github.facundoifleitas.vostighard.ui.LibraryScreen
import io.github.facundoifleitas.vostighard.ui.LocalApi
import io.github.facundoifleitas.vostighard.ui.MiniPlayer
import io.github.facundoifleitas.vostighard.ui.MostPlayedScreen
import io.github.facundoifleitas.vostighard.ui.Muted
import io.github.facundoifleitas.vostighard.ui.NowPlayingScreen
import io.github.facundoifleitas.vostighard.ui.Orange
import io.github.facundoifleitas.vostighard.ui.PairScreen
import io.github.facundoifleitas.vostighard.ui.QueueScreen
import io.github.facundoifleitas.vostighard.ui.SearchScreen
import io.github.facundoifleitas.vostighard.ui.Panel
import io.github.facundoifleitas.vostighard.ui.Raised
import io.github.facundoifleitas.vostighard.ui.VostighardTheme
import io.github.facundoifleitas.vostighard.ui.app
import io.github.facundoifleitas.vostighard.ui.rememberPlayerState
import kotlinx.serialization.Serializable

@Serializable object LibraryRoute
@Serializable object CollectionsRoute
@Serializable data class FolderRoute(val id: Long, val name: String)
@Serializable data class ArtistRoute(val id: Long)
@Serializable data class AlbumRoute(val id: Long)
@Serializable data class CollectionRoute(val id: Long)
@Serializable object NowPlayingRoute
@Serializable object SearchRoute
@Serializable object QueueRoute
@Serializable object MostPlayedRoute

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
    LaunchedEffect(api) { runCatching { api.me() }.onSuccess { app.setGuest(it.guest) } }
    CompositionLocalProvider(LocalApi provides api) { Main() }
}

@Composable
private fun Main() {
    val app = app()
    val nav = rememberNavController()
    val player = rememberPlayerState()
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { app.notices.collect { snackbar.showSnackbar(it) } }
    val entry by nav.currentBackStackEntryAsState()
    val destination = entry?.destination
    val onNowPlaying = destination?.hasRoute<NowPlayingRoute>() == true
    var tab by rememberSaveable { mutableStateOf("library") }
    when {
        destination?.hasRoute<CollectionsRoute>() == true || destination?.hasRoute<CollectionRoute>() == true ||
            destination?.hasRoute<MostPlayedRoute>() == true -> tab = "collections"
        destination?.hasRoute<LibraryRoute>() == true || destination?.hasRoute<FolderRoute>() == true -> tab = "library"
    }
    Scaffold(
        containerColor = Background,
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            if (!onNowPlaying) {
                Column {
                    if (player != null) MiniPlayer(player) { nav.navigate(NowPlayingRoute) { launchSingleTop = true } }
                    Tabs(nav, tab)
                }
            }
        },
    ) { padding ->
        NavHost(nav, startDestination = LibraryRoute, modifier = Modifier.padding(padding)) {
            composable<LibraryRoute> {
                LibraryScreen(
                    onFolder = { nav.navigate(FolderRoute(it.id, it.name)) },
                    onArtist = { nav.navigate(ArtistRoute(it)) },
                    onSearch = { nav.navigate(SearchRoute) { launchSingleTop = true } },
                    onUnpair = {
                        app.sequencer.value?.stop()
                        app.pairing.forget()
                        app.setGuest(false)
                    },
                )
            }
            composable<CollectionsRoute> {
                CollectionsScreen(onOpen = { nav.navigate(CollectionRoute(it)) }, onMostPlayed = { nav.navigate(MostPlayedRoute) })
            }
            composable<MostPlayedRoute> { MostPlayedScreen(player, onBack = { nav.popBackStack() }) }
            composable<CollectionRoute> {
                CollectionScreen(it.toRoute<CollectionRoute>().id, player, onBack = { nav.popBackStack() },
                    onArtist = { id -> nav.navigate(ArtistRoute(id)) }, onAlbum = { id -> nav.navigate(AlbumRoute(id)) })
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
            composable<NowPlayingRoute> {
                NowPlayingScreen(player, onBack = { nav.popBackStack() }, onQueue = { nav.navigate(QueueRoute) { launchSingleTop = true } })
            }
            composable<QueueRoute> { QueueScreen(player, onBack = { nav.popBackStack() }) }
            composable<SearchRoute> {
                SearchScreen(player, onBack = { nav.popBackStack() },
                    onArtist = { id -> nav.navigate(ArtistRoute(id)) }, onAlbum = { id -> nav.navigate(AlbumRoute(id)) })
            }
        }
    }
}

@Composable
private fun Tabs(nav: NavHostController, selected: String) {
    val colors = NavigationBarItemDefaults.colors(
        selectedIconColor = Orange, selectedTextColor = Orange, indicatorColor = Raised,
        unselectedIconColor = Muted, unselectedTextColor = Muted,
    )
    NavigationBar(containerColor = Panel) {
        NavigationBarItem(
            selected = selected == "library", colors = colors,
            onClick = { nav.navigate(LibraryRoute) { popUpTo(LibraryRoute) { inclusive = true }; launchSingleTop = true } },
            icon = { Icon(Glyphs.Library, contentDescription = null) }, label = { Text("Biblioteca") },
        )
        NavigationBarItem(
            selected = selected == "collections", colors = colors,
            onClick = { nav.navigate(CollectionsRoute) { popUpTo(LibraryRoute); launchSingleTop = true } },
            icon = { Icon(Glyphs.Collection, contentDescription = null) }, label = { Text("Colecciones") },
        )
    }
}

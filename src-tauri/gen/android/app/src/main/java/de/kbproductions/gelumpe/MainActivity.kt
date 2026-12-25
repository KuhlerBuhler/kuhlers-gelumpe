package de.kbproductions.gelumpe

import android.content.res.Configuration
import android.graphics.Color
import android.os.Bundle
import android.view.View
import android.webkit.WebView
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.core.graphics.Insets
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat

class MainActivity : TauriActivity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    // The page is dark in either system theme: light signs on the bars, and --color-bg-page of the design behind them.
    val bar = SystemBarStyle.dark(Color.TRANSPARENT)
    enableEdgeToEdge(bar, bar)
    super.onCreate(savedInstanceState)
    findViewById<View>(android.R.id.content).setBackgroundColor(Color.parseColor("#0a0a0b"))
    // Upright, the content view is padded by the bars. Sideways the page fills the screen and keeps clear of the camera itself (safe-area-inset in app.css).
    ViewCompat.setOnApplyWindowInsetsListener(findViewById<View>(android.R.id.content)) { view, insets ->
      val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
      val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
      if (sideways(resources.configuration)) {
        // The WebView passes the camera on to the page only while it fills the window, so it is told again once it does.
        if (view.paddingTop + view.paddingLeft + view.paddingRight > 0) view.post { ViewCompat.requestApplyInsets(view) }
        view.setPadding(0, 0, 0, ime.bottom)
        WindowInsetsCompat.Builder(insets).setInsets(WindowInsetsCompat.Type.ime(), Insets.NONE).build()
      } else {
        view.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
        WindowInsetsCompat.CONSUMED
      }
    }
    showBars(resources.configuration)
  }

  override fun onConfigurationChanged(newConfig: Configuration) {
    super.onConfigurationChanged(newConfig)
    showBars(newConfig)
  }

  /** A phone held sideways, not a tablet. */
  private fun sideways(config: Configuration) =
    config.orientation == Configuration.ORIENTATION_LANDSCAPE && config.smallestScreenWidthDp < 600

  /** Sideways the height is short, so the status and gesture bar are hidden; a swipe from the edge brings them back for a moment. */
  private fun showBars(config: Configuration) {
    val controller = WindowCompat.getInsetsController(window, window.decorView)
    controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
    if (sideways(config)) controller.hide(WindowInsetsCompat.Type.systemBars()) else controller.show(WindowInsetsCompat.Type.systemBars())
    ViewCompat.requestApplyInsets(findViewById<View>(android.R.id.content))
  }

  override fun onWebViewCreate(webView: WebView) {
    // Android draws no text below 8 px by default; on the small drawn Electribe the labels would then run into each other.
    webView.settings.minimumFontSize = 1
    webView.settings.minimumLogicalFontSize = 1
  }
}

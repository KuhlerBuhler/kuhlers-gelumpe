package de.kbproductions.gelumpe

import android.content.Intent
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
  private var page: WebView? = null

  override fun onCreate(savedInstanceState: Bundle?) {
    // The page is dark in either system theme: light signs on the bars, and --color-bg-page of the design behind them.
    val bar = SystemBarStyle.dark(Color.TRANSPARENT)
    enableEdgeToEdge(bar, bar)
    super.onCreate(savedInstanceState)
    findViewById<View>(android.R.id.content).setBackgroundColor(Color.parseColor("#0a0a0b"))
    // Upright, the content view is padded by the bars. Sideways the page fills the screen and keeps clear of the camera itself (app.css).
    ViewCompat.setOnApplyWindowInsetsListener(findViewById<View>(android.R.id.content)) { view, insets ->
      val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
      val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
      if (sideways(resources.configuration)) {
        view.setPadding(0, 0, 0, ime.bottom)
        tellCamera(insets.getInsets(WindowInsetsCompat.Type.displayCutout()))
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

  /** A WebView started upright leaves the page's safe-area-inset at 0 after a turn (measured with WebView 124), so app.css gets the widths from here too. */
  private fun tellCamera(camera: Insets) {
    val density = resources.displayMetrics.density
    page?.evaluateJavascript(
      "document.documentElement.style.setProperty('--cee-cutout-left', '${camera.left / density}px');" +
        "document.documentElement.style.setProperty('--cee-cutout-right', '${camera.right / density}px')",
      null,
    )
  }

  // For extensions Android has no type for (.VSB, .all) wry hands the file chooser an empty type list, and Android's own chooser then hides Downloads and the phone's storage.
  @Deprecated("Deprecated in Java")
  override fun startActivityForResult(intent: Intent, requestCode: Int, options: Bundle?) {
    if (intent.getStringArrayExtra(Intent.EXTRA_MIME_TYPES)?.isEmpty() == true) intent.removeExtra(Intent.EXTRA_MIME_TYPES)
    super.startActivityForResult(intent, requestCode, options)
  }

  override fun onWebViewCreate(webView: WebView) {
    page = webView
    // Android draws no text below 8 px by default; on the small drawn Electribe the labels would then run into each other.
    webView.settings.minimumFontSize = 1
    webView.settings.minimumLogicalFontSize = 1
  }
}

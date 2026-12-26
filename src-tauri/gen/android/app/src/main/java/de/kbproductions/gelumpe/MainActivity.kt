package de.kbproductions.gelumpe

import android.content.Intent
import android.os.Bundle
import android.view.View
import android.webkit.WebView
import androidx.activity.enableEdgeToEdge
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

class MainActivity : TauriActivity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    enableEdgeToEdge()
    super.onCreate(savedInstanceState)
    // Edge-to-edge draws the page under the status and navigation bar, and the page has no safe-area padding; pad the content view by the bar insets.
    ViewCompat.setOnApplyWindowInsetsListener(findViewById<View>(android.R.id.content)) { view, insets ->
      val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
      val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
      view.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
      WindowInsetsCompat.CONSUMED
    }
  }

  // For extensions Android has no type for (.VSB, .all) wry hands the file chooser an empty type list, and Android's own chooser then hides Downloads and the phone's storage.
  @Deprecated("Deprecated in Java")
  override fun startActivityForResult(intent: Intent, requestCode: Int, options: Bundle?) {
    if (intent.getStringArrayExtra(Intent.EXTRA_MIME_TYPES)?.isEmpty() == true) intent.removeExtra(Intent.EXTRA_MIME_TYPES)
    super.startActivityForResult(intent, requestCode, options)
  }

  override fun onWebViewCreate(webView: WebView) {
    // Android draws no text below 8 px by default; on the small drawn Electribe the labels would then run into each other.
    webView.settings.minimumFontSize = 1
    webView.settings.minimumLogicalFontSize = 1
  }
}

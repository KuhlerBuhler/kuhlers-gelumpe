package de.kbproductions.gelumpe

import android.Manifest
import android.app.Activity
import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import androidx.annotation.RequiresApi
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin
import java.io.File

@InvokeArg
class DeviceArgs {
  lateinit var device: String
}

@InvokeArg
class BrowseArgs {
  lateinit var url: String
}

@InvokeArg
class InstallArgs {
  lateinit var path: String
}

@InvokeArg
class StartArgs {
  lateinit var device: String
  var port: Int = 0
  lateinit var token: String
}

/** Starts and stops the services of EmulatorService.kt for src-tauri/src/emulator.rs. */
@TauriPlugin
class EmulatorPlugin(private val activity: Activity) : Plugin(activity) {
  private var asked = false
  private val startedAt = mutableMapOf<EmulatedDevice, Long>()

  private fun device(invoke: Invoke) = EmulatedDevice.of(invoke.parseArgs(DeviceArgs::class.java).device)

  @Command
  fun start(invoke: Invoke) {
    val args = invoke.parseArgs(StartArgs::class.java)
    if (activity.assets.list("")?.contains(EmulatorService.ARCHIVE) != true) {
      invoke.reject("Diese App enthält keinen Emulator.")
      return
    }
    // Without the permission the service runs just the same, only without its notification.
    val notify = Manifest.permission.POST_NOTIFICATIONS
    if (!asked && Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(activity, notify) != PackageManager.PERMISSION_GRANTED) {
      asked = true
      activity.runOnUiThread { ActivityCompat.requestPermissions(activity, arrayOf(notify), 1) }
    }
    val device = EmulatedDevice.of(args.device)
    startedAt[device] = System.currentTimeMillis()
    ContextCompat.startForegroundService(activity, Intent(activity, device.service).putExtra("port", args.port).putExtra("token", args.token))
    invoke.resolve(JSObject().put("log", device.logFile(activity).path))
  }

  @Command
  fun stop(invoke: Invoke) {
    activity.startService(Intent(activity, device(invoke).service).setAction(EmulatorService.STOP))
    invoke.resolve()
  }

  /** Shows the card of an emulated device (CardProvider) in the phone's file manager. */
  @Command
  fun card(invoke: Invoke) {
    val show = Intent(Intent.ACTION_VIEW)
      .setDataAndType(CardProvider.root(activity.packageName, device(invoke)), DocumentsContract.Root.MIME_TYPE_ITEM)
      .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
    try {
      activity.startActivity(show)
      invoke.resolve()
    } catch (error: ActivityNotFoundException) {
      invoke.reject("Keine Dateien-App gefunden, die die Karte zeigen kann.")
    }
  }

  /** Opens an outside page in the phone's browser, for the page's links (mobile.rs). */
  @Command
  fun browse(invoke: Invoke) {
    try {
      activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(invoke.parseArgs(BrowseArgs::class.java).url)))
      invoke.resolve()
    } catch (error: ActivityNotFoundException) {
      invoke.reject("Kein Browser gefunden.")
    }
  }

  /**
   * Opens Android's install dialog for a new version of the app (update.rs). While the app may not install apps yet,
   * Android leads to that setting itself and goes on with the installation afterwards.
   */
  @Command
  fun install(invoke: Invoke) {
    val apk = FileProvider.getUriForFile(activity, "${activity.packageName}.fileprovider", File(invoke.parseArgs(InstallArgs::class.java).path))
    val show = Intent(Intent.ACTION_VIEW)
      .setDataAndType(apk, "application/vnd.android.package-archive")
      .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    try {
      activity.startActivity(show)
      invoke.resolve()
    } catch (error: ActivityNotFoundException) {
      invoke.reject("Android öffnet die Installation nicht.")
    }
  }

  /** Offers the end of each device's last two logs as text to the phone's other apps, for a bug report. */
  @Command
  fun log(invoke: Invoke) {
    val logs = EmulatedDevice.values().flatMap { listOf(it.previousLog(activity), it.logFile(activity)) }.filter { it.exists() }
    if (logs.isEmpty()) {
      invoke.reject("Es gibt noch kein Protokoll, der Emulator lief noch nicht.")
      return
    }
    val text = logs.joinToString("\n\n", "GELUMPE ${BuildConfig.VERSION_NAME}, ${Build.MODEL}, Android ${Build.VERSION.RELEASE}\n\n") {
      "${it.parentFile?.name}/${it.name}\n${it.readText().takeLast(LOG_CHARS)}"
    }
    val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
    activity.startActivity(Intent.createChooser(send, null))
    invoke.resolve()
  }

  /** Why the service of the last start is gone: "stopped", "memory" or "crashed"; empty while Android does not know yet. */
  @Command
  fun ended(invoke: Invoke) {
    val device = device(invoke)
    val log = device.logFile(activity)
    val last = if (log.exists()) log.readLines().lastOrNull { it.startsWith(EmulatorService.ENDED) } else null
    val why = when {
      last != null -> if (last.endsWith(": 0")) "stopped" else "crashed"
      Build.VERSION.SDK_INT < 30 -> "crashed"
      else -> exitReason(device)
    }
    invoke.resolve(JSObject().put("why", why))
  }

  @RequiresApi(30)
  private fun exitReason(device: EmulatedDevice): String {
    val exit = activity.getSystemService(ActivityManager::class.java)
      .getHistoricalProcessExitReasons(activity.packageName, 0, 10)
      .firstOrNull { it.processName.endsWith(device.process) && it.timestamp >= (startedAt[device] ?: 0L) } ?: return ""
    return when {
      exit.reason == ApplicationExitInfo.REASON_LOW_MEMORY -> "memory"
      // a phone that does not report low memory shows it as a plain kill
      exit.reason == ApplicationExitInfo.REASON_SIGNALED && exit.status == SIGKILL -> "memory"
      exit.reason == ApplicationExitInfo.REASON_EXIT_SELF -> "stopped"
      else -> "crashed"
    }
  }

  private companion object {
    const val SIGKILL = 9
    /** Of each log: Android passes about 1 MB between apps at most. */
    const val LOG_CHARS = 50_000
  }
}

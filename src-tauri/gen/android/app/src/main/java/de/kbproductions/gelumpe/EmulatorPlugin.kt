package de.kbproductions.gelumpe

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin

@InvokeArg
class StartArgs {
  var port: Int = 0
  lateinit var token: String
}

/** Starts and stops EmulatorService for src-tauri/src/emulator.rs. */
@TauriPlugin
class EmulatorPlugin(private val activity: Activity) : Plugin(activity) {
  private var asked = false

  private fun service() = Intent(activity, EmulatorService::class.java)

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
    ContextCompat.startForegroundService(activity, service().putExtra("port", args.port).putExtra("token", args.token))
    invoke.resolve(JSObject().put("log", EmulatorService.logFile(activity).path))
  }

  @Command
  fun stop(invoke: Invoke) {
    activity.startService(service().setAction(EmulatorService.STOP))
    invoke.resolve()
  }
}

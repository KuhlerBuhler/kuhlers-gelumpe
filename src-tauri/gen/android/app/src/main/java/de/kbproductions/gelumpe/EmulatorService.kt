// SPDX-License-Identifier: GPL-2.0-or-later
package de.kbproductions.gelumpe

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.Process
import android.system.Os
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import java.io.File
import java.io.RandomAccessFile
import java.util.zip.ZipInputStream
import kotlin.system.exitProcess

/** The emulated devices, each with a service, a process and a folder of its own, so both can run at once. */
enum class EmulatedDevice(
  /** The name src-tauri/src/emulator.rs gives. */
  val id: String,
  val service: Class<out EmulatorService>,
  /** android:process of the service in the manifest. */
  val process: String,
  val script: String,
  val tokenName: String,
  val running: Int,
  val notification: Int,
  private val folderName: String,
  /** The service's variable for the card's parent folder and for its internal storage, each with the folder's name. */
  private val cardParent: Pair<String, String>,
  private val storage: Pair<String, String>,
  /** The card in the file manager (CardProvider.kt): the first part of its documents' ids, and its name. */
  val cardId: String,
  val cardName: Int,
) {
  E2("e2", EmulatorService::class.java, ":emu", "tools/emu/server.py", "E2_EMU_TOKEN", R.string.emulator_running, 1,
    "emulator", "GELUMPE_SD_DIR" to "sd", "GELUMPE_FLASH_DIR" to "flash", "card", R.string.card_name),
  ESX("esx", EsxEmulatorService::class.java, ":esx", "tools/esx/emu/server.py", "ESX_EMU_TOKEN", R.string.emulator_running_esx, 2,
    "esx-emulator", "GELUMPE_SM_DIR" to "sm", "GELUMPE_NAND_DIR" to "nand", "smartmedia", R.string.card_name_esx);

  /** Card, internal storage and log: private to the app and left out of its backup. */
  fun folder(context: Context) = File(context.noBackupFilesDir, folderName).apply { mkdirs() }

  /** The card's files, laid out by the service's cardstore.py: the copy of a real card while there is one, else the emulator's own. */
  fun cardFolder(context: Context) = File(folder(context), cardParent.second).let { sd -> File(sd, "copy").takeIf { it.isDirectory } ?: File(sd, "card") }

  fun logFile(context: Context) = File(folder(context), "emu.log")

  /** The log of the start before: after a crash the page starts the service again at once. */
  fun previousLog(context: Context) = File(folder(context), "emu-previous.log")

  fun folderVariables(context: Context) = listOf(cardParent, storage).associate { (name, folder) -> name to "${folder(context)}/$folder" }

  companion object {
    fun of(id: String) = values().first { it.id == id }
  }
}

/**
 * The Electribe 2's emulator service (tools/emu/server.py) in a process of its own, ":emu": a crash or its memory does not take
 * the page along, and server.py ends its process. It is a foreground service from start to end, and server.py ends 60 s after its last use.
 */
open class EmulatorService : Service() {
  protected open val device get() = EmulatedDevice.E2

  /** The key of the start this process serves, null before. */
  private var serving: String? = null
  private var leaving = false

  private external fun run(home: String, script: String, port: String, log: String): Int

  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == STOP) {
      if (serving != null) leave() else stopSelf()
      return START_NOT_STICKY
    }
    showNotification()
    val port = intent?.getIntExtra("port", 0) ?: 0
    val token = intent?.getStringExtra("token")
    if (port == 0 || token == null) return START_NOT_STICKY
    if (serving != null) {
      // Another key: the app was closed meanwhile and no longer knows this service. It saves and makes room; the app asks again.
      if (serving != token) leave()
      return START_NOT_STICKY
    }
    serving = token
    Thread(null, { python(port, token) }, "python", 16L shl 20).start()
    return START_NOT_STICKY
  }

  /** The app was swiped away in the overview: the emulator goes with it. */
  override fun onTaskRemoved(rootIntent: Intent?) {
    if (serving != null) leave() else stopSelf()
  }

  /** Python's handler saves card and flash and leaves (server.py, leave). */
  private fun leave() {
    if (leaving) return
    leaving = true
    Process.sendSignal(Process.myPid(), SIGTERM)
  }

  private fun showNotification() {
    if (Build.VERSION.SDK_INT >= 26) {
      getSystemService(NotificationManager::class.java)
        .createNotificationChannel(NotificationChannel(CHANNEL, "Emulator", NotificationManager.IMPORTANCE_LOW))
    }
    val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
    val stop = PendingIntent.getService(this, 1, Intent(this, javaClass).setAction(STOP), PendingIntent.FLAG_IMMUTABLE)
    val notification = NotificationCompat.Builder(this, CHANNEL)
      .setSmallIcon(android.R.drawable.ic_media_play)
      .setContentTitle(getString(device.running))
      .setContentIntent(open)
      .setOngoing(true)
      .addAction(0, getString(R.string.emulator_stop), stop)
      .build()
    val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
    ServiceCompat.startForeground(this, device.notification, notification, type)
  }

  private fun python(port: Int, token: String) {
    val log = device.logFile(this)
    val code = try {
      log.renameTo(device.previousLog(this))
      val home = unpacked()
      val env = mapOf(
        "HOME" to device.folder(this).path,
        "TMPDIR" to cacheDir.path,
        "PYTHONPATH" to "$home/site",
        "PYTHONDONTWRITEBYTECODE" to "1",
        device.tokenName to token,
        "GELUMPE_EMBEDDED" to "1",
        // the firmware check: each part has a machine with its own memory, and two cores stay for the page
        "GELUMPE_JOBS" to (Runtime.getRuntime().availableProcessors() - 2).coerceIn(1, 4).toString(),
        "GELUMPE_APP_VERSION" to BuildConfig.VERSION_NAME,
        "GELUMPE_CACHE_DIR" to "$cacheDir/emu",
        // the libraries stay inside the APK; the linker takes this form of a path
        "GELUMPE_NATIVE_DIR" to "${applicationInfo.sourceDir}!/lib/arm64-v8a",
      ) + device.folderVariables(this)
      env.forEach { (name, value) -> Os.setenv(name, value, true) }
      System.loadLibrary("gelumpe_starter")
      run(home.path, "$home/app/${device.script}", port.toString(), log.path).toString()
    } catch (error: Throwable) {
      error.toString()
    }
    log.appendText("\n$ENDED (Port $port): $code\n")
    exitProcess(0)
  }

  /** The files of assets/emulator.zip, unpacked once per installed version; the other device's process waits meanwhile. */
  private fun unpacked(): File = RandomAccessFile(File(noBackupFilesDir, "unpack.lock"), "rw").use { file ->
    file.channel.lock().use { unpackedAlone() }
  }

  private fun unpackedAlone(): File {
    val home = File(noBackupFilesDir, "python-${packageManager.getPackageInfo(packageName, 0).lastUpdateTime}")
    val done = File(home, "done")
    if (done.exists()) return home
    noBackupFilesDir.listFiles { file -> file.name.startsWith("python-") }?.forEach { it.deleteRecursively() }
    ZipInputStream(assets.open(ARCHIVE)).use { zip ->
      generateSequence { zip.nextEntry }.forEach { entry ->
        val file = File(home, entry.name)
        if (!file.canonicalPath.startsWith("${home.canonicalPath}/")) throw SecurityException(entry.name)
        if (entry.isDirectory) {
          file.mkdirs()
        } else {
          file.parentFile?.mkdirs()
          file.outputStream().use { zip.copyTo(it) }
          if (file.extension == "so") file.setReadOnly()   // Android loads no writable library from target SDK 37 on
        }
      }
    }
    done.createNewFile()
    return home
  }

  companion object {
    const val STOP = "de.kbproductions.gelumpe.STOP_EMULATOR"
    const val ARCHIVE = "emulator.zip"
    /** Starts the last line of the log; src-tauri/src/emulator.rs looks for it with the port of its own start. */
    const val ENDED = "Dienst beendet"
    private const val CHANNEL = "emulator"
    private const val SIGTERM = 15
  }
}

/** The ESX-1's emulator service (tools/esx/emu/server.py), in the process ":esx". */
class EsxEmulatorService : EmulatorService() {
  override val device get() = EmulatedDevice.ESX
}

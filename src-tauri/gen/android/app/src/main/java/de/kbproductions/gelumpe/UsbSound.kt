package de.kbproductions.gelumpe

import android.app.Activity
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbManager
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.os.PowerManager
import android.os.Process
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin
import java.io.File
import kotlin.concurrent.thread

/** The Rust side, src-tauri/src/sound/android.rs. */
object UsbSound {
  /** The next sound for the output `turn`; false when that output has ended. */
  external fun fill(turn: Int, block: FloatArray): Boolean

  /** Whether the Electribe's sound is being read. */
  external fun running(): Boolean

  /** Closes a recording and gives the Electribe free. */
  external fun end()
}

@InvokeArg
class PlayArgs {
  var turn: Int = 0
}

/** Finds and opens the Electribe on the phone's USB port and plays what Rust reads from it. */
@TauriPlugin
class SoundPlugin(private val activity: Activity) : Plugin(activity) {
  /** Null on a phone that takes no USB devices. */
  private val usb = activity.getSystemService(UsbManager::class.java)

  private fun electribe() = usb?.deviceList?.values?.firstOrNull { it.vendorId == KORG && it.productId in ELECTRIBES }

  private fun hasSound(device: UsbDevice) =
    (0 until device.interfaceCount).map(device::getInterface).any { it.id == INTERFACE && it.interfaceClass == UsbConstants.USB_CLASS_VENDOR_SPEC }

  /** none: no Electribe on USB, off: one without the sound interface, ready. */
  @Command
  fun device(invoke: Invoke) {
    val device = electribe()
    invoke.resolve(JSObject().put("device", if (device == null) "none" else if (hasSound(device)) "ready" else "off"))
  }

  @Command
  fun open(invoke: Invoke) {
    val usb = usb ?: return invoke.reject("usb-none")
    val device = electribe() ?: return invoke.reject("usb-none")
    if (!hasSound(device)) return invoke.reject("usb-off")
    if (usb.hasPermission(device)) return connect(usb, device, invoke)
    val answer = object : BroadcastReceiver() {
      override fun onReceive(context: Context, intent: Intent) {
        activity.unregisterReceiver(this)
        when {
          electribe() != device -> invoke.reject("usb-none")
          usb.hasPermission(device) -> connect(usb, device, invoke)
          else -> invoke.reject("usb-denied")
        }
      }
    }
    ContextCompat.registerReceiver(activity, answer, IntentFilter(ANSWER), ContextCompat.RECEIVER_NOT_EXPORTED)
    val back = Intent(ANSWER).setPackage(activity.packageName)
    usb.requestPermission(device, PendingIntent.getBroadcast(activity, 0, back, PendingIntent.FLAG_IMMUTABLE))
  }

  /** Rust gets a descriptor of its own; the Electribe stays open until Rust closes it. No interface is claimed here, so MIDI stays with the system. */
  private fun connect(usb: UsbManager, device: UsbDevice, invoke: Invoke) {
    val connection = try { usb.openDevice(device) } catch (error: SecurityException) { null } ?: return invoke.reject("usb-none")
    try {
      invoke.resolve(JSObject().put("fd", ParcelFileDescriptor.fromFd(connection.fileDescriptor).detachFd()))
    } catch (error: java.io.IOException) {
      invoke.reject(error.toString())
    } finally {
      connection.close()
    }
  }

  /** The recordings: private to the app and left out of its backup, which would not take more than 25 MB. */
  @Command
  fun folder(invoke: Invoke) {
    invoke.resolve(JSObject().put("path", File(activity.noBackupFilesDir, "recordings").path))
  }

  @Command
  fun stay(invoke: Invoke) {
    activity.startService(Intent(activity, UsbSoundService::class.java))
    invoke.resolve()
  }

  @Command
  fun play(invoke: Invoke) {
    val turn = invoke.parseArgs(PlayArgs::class.java).turn
    val first = output()
    thread(name = "usb-sound") {
      Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
      val block = FloatArray(BLOCK * 2)
      var output: AudioTrack? = first
      var gaps = 0
      while (UsbSound.fill(turn, block)) {
        if ((output?.write(block, 0, block.size, AudioTrack.WRITE_BLOCKING) ?: -1) >= 0) {
          val now = output?.underrunCount ?: 0
          if (now > gaps) output?.let { it.setBufferSizeInFrames(it.bufferSizeInFrames + BLOCK) }
          gaps = now
          continue
        }
        // Android's sound service began anew
        output?.release()
        output = try { output() } catch (error: RuntimeException) { null }
        if (output == null) Thread.sleep(1000)
      }
      output?.release()
    }
    invoke.resolve()
  }

  /**
   * Android brings the sound to the speaker or the headphones, and moves it when that changes. A full buffer is delay, so
   * only 20 ms of it are used at first and 10 ms more after each gap.
   */
  private fun output(): AudioTrack {
    val least = AudioTrack.getMinBufferSize(RATE, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_FLOAT)
    val builder = AudioTrack.Builder()
      .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
      .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_FLOAT).setSampleRate(RATE).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
      .setBufferSizeInBytes(maxOf(least, 4 * BLOCK * FRAME))
    if (Build.VERSION.SDK_INT >= 26) builder.setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
    return builder.build().apply {
      setBufferSizeInFrames(2 * BLOCK)
      play()
    }
  }

  private companion object {
    const val KORG = 0x0944
    /** The red and the blue Electribe 2. */
    val ELECTRIBES = setOf(0x012E, 0x012D)
    const val INTERFACE = 1
    const val ANSWER = "de.kbproductions.gelumpe.USB_ANSWER"
    const val RATE = 48_000
    /** 10 ms. */
    const val BLOCK = 480
    /** Two floats. */
    const val FRAME = 8
  }
}

/** Keeps the app and its processor going while the sound is read, also behind other apps and with the screen off. */
class UsbSoundService : Service() {
  private val clock = Handler(Looper.getMainLooper())
  private var awake: PowerManager.WakeLock? = null
  private var latest = 0

  private val look = object : Runnable {
    override fun run() {
      if (UsbSound.running() || !stopSelfResult(latest)) clock.postDelayed(this, 1000)
    }
  }

  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    latest = startId
    clock.removeCallbacks(look)
    clock.post(look)
    if (awake != null) return START_NOT_STICKY
    awake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "gelumpe:usb-sound").apply { acquire() }
    if (Build.VERSION.SDK_INT >= 26) {
      getSystemService(NotificationManager::class.java)
        .createNotificationChannel(NotificationChannel(CHANNEL, getString(R.string.usb_sound), NotificationManager.IMPORTANCE_LOW))
    }
    val notification = NotificationCompat.Builder(this, CHANNEL)
      .setSmallIcon(android.R.drawable.ic_media_play)
      .setContentTitle(getString(R.string.usb_sound_running))
      .setContentIntent(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE))
      .setOngoing(true)
      .build()
    val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE else 0
    try {
      ServiceCompat.startForeground(this, NOTIFICATION, notification, type)
    } catch (error: RuntimeException) {
      // The Electribe was unplugged just now, or the app is already behind another: the sound goes on while the app is in front.
      android.util.Log.w("UsbSoundService", error)
    }
    return START_NOT_STICKY
  }

  /** The app was swiped away in the overview: the sound ends, a recording is closed. */
  override fun onTaskRemoved(rootIntent: Intent?) = UsbSound.end()

  override fun onDestroy() {
    clock.removeCallbacks(look)
    awake?.release()
  }

  private companion object {
    const val CHANNEL = "usb-sound"
    /** 1 and 2 are the emulators' (EmulatorService.kt). */
    const val NOTIFICATION = 3
  }
}

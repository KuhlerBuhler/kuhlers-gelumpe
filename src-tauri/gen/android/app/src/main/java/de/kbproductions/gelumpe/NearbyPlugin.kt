package de.kbproductions.gelumpe

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothGattServer
import android.bluetooth.BluetoothGattServerCallback
import android.bluetooth.BluetoothGattService
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.BluetoothServerSocket
import android.bluetooth.BluetoothSocket
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.ContentValues
import android.content.Intent
import android.os.Build
import android.os.ParcelFileDescriptor
import android.os.ParcelUuid
import android.provider.MediaStore
import android.provider.Settings
import android.system.ErrnoException
import android.system.Os
import android.system.OsConstants
import androidx.activity.result.ActivityResult
import androidx.annotation.RequiresApi
import app.tauri.PermissionState
import app.tauri.annotation.ActivityCallback
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.Permission
import app.tauri.annotation.PermissionCallback
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSArray
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin
import java.io.File
import java.io.FileDescriptor
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.util.UUID
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread

@InvokeArg
class DialArgs {
  lateinit var id: String
}

@InvokeArg
class KeepArgs {
  lateinit var path: String
  lateinit var name: String
}

/**
 * Bluetooth Low Energy for src-tauri/src/nearby/radio/android.rs: finds other apps, opens L2CAP channels to them and
 * accepts theirs. The bytes of a channel go through a socket pair whose other end Rust reads and writes. Windows has no such
 * channels: then the pair carries the GATT values of radio/gatt.rs, one by one.
 */
@SuppressLint("MissingPermission")
@TauriPlugin(
  permissions = [
    Permission(
      strings = [Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT, Manifest.permission.BLUETOOTH_ADVERTISE],
      alias = NearbyPlugin.BLUETOOTH,
    ),
    Permission(strings = [Manifest.permission.ACCESS_FINE_LOCATION], alias = NearbyPlugin.PLACE),
    Permission(strings = ["android.permission.ACCESS_LOCAL_NETWORK"], alias = NearbyPlugin.NETWORK),
  ],
)
class NearbyPlugin(private val activity: Activity) : Plugin(activity) {
  private val manager = activity.getSystemService(BluetoothManager::class.java)
  private val adapter: BluetoothAdapter? get() = manager?.adapter
  private val seen = ConcurrentHashMap<String, ScanResult>()
  private var scan: ScanCallback? = null
  private var door: Door? = null

  /** Rust picks its text by these words. */
  private fun Invoke.off() = reject("off")
  private fun Invoke.gone(e: Exception) = reject("gone", e)

  /** What the person has called this phone. */
  @Command
  fun name(invoke: Invoke) {
    val name = Settings.Global.getString(activity.contentResolver, Settings.Global.DEVICE_NAME)
    invoke.resolve(JSObject().put("name", name ?: Build.MODEL))
  }

  /** Asks for what is missing: the permissions, then to switch Bluetooth on. */
  @Command
  fun ready(invoke: Invoke) {
    if (Build.VERSION.SDK_INT < 29 || adapter == null) return invoke.reject("missing")
    val need = buildList {
      add(if (Build.VERSION.SDK_INT >= 31) BLUETOOTH else PLACE)
      if (Build.VERSION.SDK_INT >= 37) add(NETWORK)
    }.filter { getPermissionState(it) != PermissionState.GRANTED }
    if (need.isEmpty()) switchOn(invoke) else requestPermissionForAliases(need.toTypedArray(), invoke, "asked")
  }

  /** Without the local network the file goes over Bluetooth. */
  @PermissionCallback
  fun asked(invoke: Invoke) {
    val bluetooth = if (Build.VERSION.SDK_INT >= 31) BLUETOOTH else PLACE
    if (getPermissionState(bluetooth) == PermissionState.GRANTED) switchOn(invoke) else invoke.off()
  }

  private fun switchOn(invoke: Invoke) {
    if (adapter?.isEnabled == true) return invoke.resolve()
    startActivityForResult(invoke, Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE), "switched")
  }

  @ActivityCallback
  fun switched(invoke: Invoke, result: ActivityResult) {
    if (result.resultCode == Activity.RESULT_OK) invoke.resolve() else invoke.off()
  }

  @Command
  fun look(invoke: Invoke) {
    val scanner = adapter?.bluetoothLeScanner ?: return invoke.off()
    stopScan()
    seen.clear()
    val callback = object : ScanCallback() {
      override fun onScanResult(type: Int, result: ScanResult) {
        seen[result.device.address] = result
      }
    }
    scan = callback
    scanner.startScan(
      listOf(ScanFilter.Builder().setServiceUuid(ParcelUuid(SERVICE)).build()),
      ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(),
      callback,
    )
    invoke.resolve()
  }

  @Command
  fun seen(invoke: Invoke) {
    val list = JSArray()
    for ((id, result) in seen) list.put(JSObject().put("id", id).put("name", result.scanRecord?.deviceName ?: ""))
    invoke.resolve(JSObject().put("devices", list))
  }

  @Command
  fun unlook(invoke: Invoke) {
    stopScan()
    invoke.resolve()
  }

  private fun stopScan() {
    scan?.let { adapter?.bluetoothLeScanner?.stopScan(it) }
    scan = null
  }

  @RequiresApi(29)
  @Command
  fun dial(invoke: Invoke) {
    val device = seen[invoke.parseArgs(DialArgs::class.java).id]?.device ?: return invoke.reject("gone")
    // A running scan takes air time from the connection.
    stopScan()
    thread(name = "nearby-dial") {
      val call = Call()
      val gatt = device.connectGatt(activity, false, call, BluetoothDevice.TRANSPORT_LE)
      try {
        val psm = call.psm.get(DIAL_SECONDS, TimeUnit.SECONDS)
        if (psm == NO_CHANNEL) {
          val line = call.line(gatt)
          return@thread invoke.resolve(JSObject().put("fd", line.rust()).put("room", call.room))
        }
        val socket = device.createInsecureL2capChannel(psm)
        socket.connect()
        invoke.resolve(JSObject().put("fd", bridge(socket) { gatt.disconnect(); gatt.close() }))
      } catch (e: Exception) {
        gatt.disconnect()
        gatt.close()
        invoke.gone(e)
      }
    }
  }

  /** Reads the channel number from the other side's card, and is the line itself if that side has no channels. */
  private inner class Call : BluetoothGattCallback() {
    val psm = CompletableFuture<Int>()
    private val sized = CompletableFuture<Int>()
    private val heard = CompletableFuture<Unit>()
    private var line: Values? = null
    val room get() = sized.get() - VALUE_HEAD

    @Suppress("DEPRECATION")
    fun line(gatt: BluetoothGatt): Values {
      gatt.requestMtu(LARGEST_MTU)
      sized.get(DIAL_SECONDS, TimeUnit.SECONDS)
      val parts = gatt.getService(SERVICE)
      val (up, down) = listOf(UP, DOWN).map { parts.getCharacteristic(it) ?: throw IOException("no GATT line") }
      up.writeType = BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE
      gatt.setCharacteristicNotification(down, true)
      val ask = down.getDescriptor(ASK) ?: throw IOException("no notifications")
      ask.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
      // The system takes one request at a time, and the other side may have one of its own under way.
      while (!heard.isDone && !gatt.writeDescriptor(ask)) Thread.sleep(BUSY_MS)
      heard.get(DIAL_SECONDS, TimeUnit.SECONDS)
      return Values({ up.value = it; gatt.writeCharacteristic(up) }) { gatt.disconnect(); gatt.close() }.also {
        line = it
        it.start()
      }
    }

    override fun onMtuChanged(gatt: BluetoothGatt, mtu: Int, status: Int) {
      sized.complete(mtu)
    }

    override fun onDescriptorWrite(gatt: BluetoothGatt, ask: BluetoothGattDescriptor, status: Int) {
      if (status == BluetoothGatt.GATT_SUCCESS) heard.complete(Unit) else heard.completeExceptionally(IOException("status $status"))
    }

    override fun onCharacteristicWrite(gatt: BluetoothGatt, up: BluetoothGattCharacteristic, status: Int) {
      line?.sent()
    }

    @Deprecated("Android 13 and later call it as well")
    override fun onCharacteristicChanged(gatt: BluetoothGatt, down: BluetoothGattCharacteristic) {
      @Suppress("DEPRECATION") line?.take(down.value)
    }

    override fun onConnectionStateChange(gatt: BluetoothGatt, status: Int, state: Int) {
      if (state == BluetoothProfile.STATE_CONNECTED) {
        hurry(gatt)
        gatt.discoverServices()
      } else if (state == BluetoothProfile.STATE_DISCONNECTED) {
        val gone = IOException("disconnected, status $status")
        for (wait in listOf(psm, sized, heard)) wait.completeExceptionally(gone)
        line?.end()
      }
    }

    override fun onServicesDiscovered(gatt: BluetoothGatt, status: Int) {
      val card = gatt.services.firstNotNullOfOrNull { it.getCharacteristic(CARD) }
      if (card == null || !gatt.readCharacteristic(card)) psm.completeExceptionally(IOException("no card"))
    }

    @Deprecated("Android 13 and later call it as well")
    override fun onCharacteristicRead(gatt: BluetoothGatt, card: BluetoothGattCharacteristic, status: Int) {
      @Suppress("DEPRECATION") val value = card.value
      if (status != BluetoothGatt.GATT_SUCCESS || value == null || value.size < 3 || value[0].toInt() != VERSION) {
        psm.completeExceptionally(IOException("card not readable, status $status"))
      } else {
        psm.complete((value[1].toInt() and 0xff shl 8) or (value[2].toInt() and 0xff))
      }
    }
  }

  /** Measured with a Mac: 56 KB/s with it, 29 KB/s without. */
  private fun hurry(gatt: BluetoothGatt) {
    gatt.requestConnectionPriority(BluetoothGatt.CONNECTION_PRIORITY_HIGH)
    gatt.setPreferredPhy(BluetoothDevice.PHY_LE_2M_MASK, BluetoothDevice.PHY_LE_2M_MASK, BluetoothDevice.PHY_OPTION_NO_PREFERRED)
  }

  @RequiresApi(29)
  @Command
  fun open(invoke: Invoke) {
    door?.shut()
    door = null
    try {
      door = Door().also { it.start(invoke) }
    } catch (e: Exception) {
      invoke.reject("off", e)
    }
  }

  /** Answers with the next connection; rejected once the door is shut. */
  @Command
  fun accept(invoke: Invoke) {
    val open = door ?: return invoke.reject("shut")
    thread(name = "nearby-accept") {
      val channel = open.next()
      if (channel == null) invoke.reject("shut") else invoke.resolve(channel)
    }
  }

  @Command
  fun shut(invoke: Invoke) {
    door?.shut()
    door = null
    invoke.resolve()
  }

  /** Lets other apps find and connect to this one. */
  @RequiresApi(29)
  private inner class Door {
    private val server: BluetoothServerSocket = adapter!!.listenUsingInsecureL2capChannel()
    private val waiting = LinkedBlockingQueue<JSObject>()
    private val hurried = ConcurrentHashMap<String, BluetoothGatt>()
    private val lines = ConcurrentHashMap<String, Values>()
    private val down = BluetoothGattCharacteristic(DOWN, BluetoothGattCharacteristic.PROPERTY_NOTIFY, 0).apply {
      addDescriptor(BluetoothGattDescriptor(ASK, BluetoothGattDescriptor.PERMISSION_READ or BluetoothGattDescriptor.PERMISSION_WRITE))
    }
    private lateinit var gatt: BluetoothGattServer
    private lateinit var advertising: AdvertiseCallback

    fun start(invoke: Invoke) {
      val psm = server.psm
      val value = byteArrayOf(VERSION.toByte(), (psm shr 8).toByte(), psm.toByte())
      advertising = object : AdvertiseCallback() {
        override fun onStartSuccess(settings: AdvertiseSettings) = invoke.resolve()
        override fun onStartFailure(code: Int) = invoke.reject("advertising failed: $code")
      }
      gatt = manager!!.openGattServer(activity, object : BluetoothGattServerCallback() {
        override fun onServiceAdded(status: Int, added: BluetoothGattService) = advertise()

        // As the called side this app can only ask for a faster connection over a client of its own.
        override fun onConnectionStateChange(device: BluetoothDevice, status: Int, state: Int) {
          if (state == BluetoothProfile.STATE_CONNECTED) {
            hurried.computeIfAbsent(device.address) {
              device.connectGatt(activity, false, object : BluetoothGattCallback() {
                override fun onConnectionStateChange(gatt: BluetoothGatt, status: Int, state: Int) {
                  if (state == BluetoothProfile.STATE_CONNECTED) hurry(gatt)
                }
              }, BluetoothDevice.TRANSPORT_LE)
            }
          } else {
            lines.remove(device.address)?.end()
            letGo(device.address)
          }
        }

        override fun onDescriptorWriteRequest(device: BluetoothDevice, id: Int, ask: BluetoothGattDescriptor, prepared: Boolean, answer: Boolean, offset: Int, value: ByteArray) {
          if (answer) gatt.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, offset, value)
        }

        override fun onCharacteristicWriteRequest(device: BluetoothDevice, id: Int, up: BluetoothGattCharacteristic, prepared: Boolean, answer: Boolean, offset: Int, value: ByteArray) {
          if (answer) gatt.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, offset, value)
          if (value.firstOrNull() == OPEN) openLine(device)
          lines[device.address]?.take(value)
        }

        override fun onNotificationSent(device: BluetoothDevice, status: Int) {
          lines[device.address]?.sent()
        }

        override fun onCharacteristicReadRequest(device: BluetoothDevice, id: Int, offset: Int, card: BluetoothGattCharacteristic) {
          gatt.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, offset, value.drop(offset).toByteArray())
        }
      })
      gatt.addService(
        BluetoothGattService(SERVICE, BluetoothGattService.SERVICE_TYPE_PRIMARY).apply {
          addCharacteristic(
            BluetoothGattCharacteristic(CARD, BluetoothGattCharacteristic.PROPERTY_READ, BluetoothGattCharacteristic.PERMISSION_READ),
          )
          addCharacteristic(
            BluetoothGattCharacteristic(UP, BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE, BluetoothGattCharacteristic.PERMISSION_WRITE),
          )
          addCharacteristic(down)
        },
      )
      thread(name = "nearby-door") {
        try {
          while (true) {
            val socket = server.accept()
            waiting.put(JSObject().put("fd", bridge(socket) { letGo(socket.remoteDevice.address) }))
          }
        } catch (_: IOException) {
          waiting.put(SHUT)
        }
      }
    }

    private fun advertise() {
      adapter?.bluetoothLeAdvertiser?.startAdvertising(
        AdvertiseSettings.Builder().setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY).setConnectable(true).build(),
        AdvertiseData.Builder().addServiceUuid(ParcelUuid(SERVICE)).build(),
        AdvertiseData.Builder().setIncludeDeviceName(true).build(),
        advertising,
      )
    }

    @Suppress("DEPRECATION")
    private fun openLine(device: BluetoothDevice) {
      val made = Values({ down.value = it; gatt.notifyCharacteristicChanged(device, down, false) }) {}
      lines.put(device.address, made)?.end()
      made.start()
      waiting.put(JSObject().put("fd", made.rust()).put("values", true))
    }

    private fun letGo(address: String) {
      hurried.remove(address)?.run { disconnect(); close() }
    }

    fun next(): JSObject? {
      val channel = waiting.take()
      if (channel !== SHUT) return channel
      waiting.put(SHUT)
      return null
    }

    fun shut() {
      adapter?.bluetoothLeAdvertiser?.stopAdvertising(advertising)
      server.close()
      lines.values.forEach { it.end() }
      gatt.close()
      hurried.keys.forEach(::letGo)
    }
  }

  /**
   * A line of GATT values: each packet of the pair is one. `send` gives whether the system has taken a value; the next one may
   * follow once it says `sent`. `after` runs when Rust has hung up.
   */
  private class Values(private val send: (ByteArray) -> Boolean, private val after: () -> Unit) {
    private val mine = FileDescriptor()
    private val theirs = FileDescriptor()
    private val turn = Semaphore(0)
    @Volatile private var over = false

    init {
      Os.socketpair(OsConstants.AF_UNIX, OsConstants.SOCK_SEQPACKET, 0, mine, theirs)
    }

    /** The end for Rust, handed over once. */
    fun rust(): Int = ParcelFileDescriptor.dup(theirs).detachFd().also { Os.close(theirs) }

    fun start() = thread(name = "nearby-values") {
      val buffer = ByteArray(LARGEST_MTU)
      try {
        while (true) {
          val n = Os.read(mine, buffer, 0, buffer.size)
          if (n <= 0) break
          val value = buffer.copyOf(n)
          while (!over && !send(value)) Thread.sleep(BUSY_MS)
          if (!over) turn.tryAcquire(SENT_SECONDS, TimeUnit.SECONDS)
        }
      } catch (_: ErrnoException) {
        // The line has ended.
      }
      synchronized(this) {
        over = true
        Os.close(mine)
      }
      after()
    }

    fun take(value: ByteArray) = synchronized(this) {
      try {
        if (!over) Os.write(mine, value, 0, value.size)
      } catch (_: ErrnoException) {
        // Rust has hung up.
      }
    }

    fun sent() = turn.release()

    fun end() = synchronized(this) {
      if (over) return
      over = true
      turn.release()
      try {
        Os.shutdown(mine, OsConstants.SHUT_RDWR)
      } catch (_: ErrnoException) {
        // Rust has hung up.
      }
    }
  }

  /** The end for Rust; the other end is copied from and to the channel until either side hangs up. */
  private fun bridge(socket: BluetoothSocket, after: () -> Unit): Int {
    val (rust, mine) = ParcelFileDescriptor.createSocketPair()
    val open = AtomicInteger(2)
    fun copy(name: String, from: InputStream, to: OutputStream) = thread(name = name) {
      try {
        val buffer = ByteArray(16 * 1024)
        while (true) {
          val n = from.read(buffer)
          if (n < 0) break
          to.write(buffer, 0, n)
        }
      } catch (_: IOException) {
        // The other direction ends with it.
      }
      try {
        Os.shutdown(mine.fileDescriptor, OsConstants.SHUT_RDWR)
      } catch (_: Exception) {
        // Rust has closed its end already.
      }
      socket.close()
      if (open.decrementAndGet() == 0) {
        mine.close()
        after()
      }
    }
    copy("nearby-in", socket.inputStream, FileOutputStream(mine.fileDescriptor))
    copy("nearby-out", FileInputStream(mine.fileDescriptor), socket.outputStream)
    return rust.detachFd()
  }

  /** Moves a received file into the phone's Downloads; the system picks a free name. */
  @RequiresApi(29)
  @Command
  fun keep(invoke: Invoke) {
    val args = invoke.parseArgs(KeepArgs::class.java)
    val resolver = activity.contentResolver
    val values = ContentValues().apply {
      put(MediaStore.Downloads.DISPLAY_NAME, args.name)
      put(MediaStore.Downloads.MIME_TYPE, "application/octet-stream")
      put(MediaStore.Downloads.IS_PENDING, 1)
    }
    val target = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return invoke.reject("disk")
    try {
      val source = File(args.path)
      resolver.openOutputStream(target)!!.use { out -> source.inputStream().use { it.copyTo(out) } }
      resolver.update(target, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null)
      source.delete()
      val name = resolver.query(target, arrayOf(MediaStore.Downloads.DISPLAY_NAME), null, null, null)?.use {
        if (it.moveToFirst()) it.getString(0) else null
      }
      invoke.resolve(JSObject().put("name", name ?: args.name))
    } catch (e: IOException) {
      resolver.delete(target, null, null)
      invoke.reject("disk", e)
    }
  }

  companion object {
    const val BLUETOOTH = "bluetooth"
    const val PLACE = "place"
    const val NETWORK = "network"
    private const val VERSION = 1
    private const val DIAL_SECONDS = 20L
    private val SHUT = JSObject()
    /** Instead of a channel number: the line goes through GATT values. */
    private const val NO_CHANNEL = 0
    /** The kind of the first packet of a line (radio/gatt.rs). */
    private const val OPEN: Byte = 1
    private const val LARGEST_MTU = 517
    /** What GATT needs of each value. */
    private const val VALUE_HEAD = 3
    private const val SENT_SECONDS = 5L
    private const val BUSY_MS = 5L
    /** The same as in src-tauri/src/nearby/radio.rs. */
    private val SERVICE: UUID = UUID.fromString("6e8b5a10-2c1d-4f6e-9a57-0d6b1c7e1225")
    private val CARD: UUID = UUID.fromString("6e8b5a11-2c1d-4f6e-9a57-0d6b1c7e1225")
    private val UP: UUID = UUID.fromString("6e8b5a12-2c1d-4f6e-9a57-0d6b1c7e1225")
    private val DOWN: UUID = UUID.fromString("6e8b5a13-2c1d-4f6e-9a57-0d6b1c7e1225")
    /** The standard's descriptor by which a client asks for notifications. */
    private val ASK: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
  }
}

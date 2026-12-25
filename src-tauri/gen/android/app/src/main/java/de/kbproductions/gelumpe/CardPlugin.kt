package de.kbproductions.gelumpe

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.webkit.MimeTypeMap
import androidx.activity.result.ActivityResult
import app.tauri.annotation.ActivityCallback
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSArray
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.Executors

@InvokeArg
class CardArgs {
  lateinit var root: String
  lateinit var path: String
  var file: String = ""
}

/**
 * The Electribe's SD card in the phone, for src-tauri/src/card_android.rs. Android gives an app no path to a card: the person
 * opens its folder once in the system's picker, and the app keeps that permission. A `root` is the address of the opened
 * folder, a `path` starts at the card's top folder ("KORG/..."). Android 11 and later refuse the top folder of many
 * cards, so the opened folder is the card's KORG folder or the one that holds it.
 */
@TauriPlugin
class CardPlugin(private val activity: Activity) : Plugin(activity) {
  private class Node(val id: String, val name: String, val dir: Boolean, val size: Long, val modified: Long)

  private val work = Executors.newSingleThreadExecutor()
  private val files get() = activity.contentResolver
  private val volumes get() = activity.getSystemService(StorageManager::class.java).storageVolumes

  /** The card's files are read and written away from the main thread; what goes wrong is the command's answer. */
  private fun run(invoke: Invoke, job: () -> JSObject) = work.execute {
    try {
      invoke.resolve(job())
    } catch (error: Exception) {
      invoke.reject(error.message ?: error.toString())
    }
  }

  private fun list(items: List<JSObject>) = JSArray().apply { items.forEach { put(it) } }

  private fun query(address: Uri): List<Node>? {
    val columns = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED)
    return files.query(address, columns, null, null, null)?.use { rows ->
      generateSequence { if (rows.moveToNext()) rows else null }.map {
        Node(it.getString(0), it.getString(1) ?: "", it.getString(2) == Document.MIME_TYPE_DIR, it.getLong(3), it.getLong(4))
      }.toList()
    }
  }

  private fun document(root: Uri, id: String) = DocumentsContract.buildDocumentUriUsingTree(root, id)

  private fun top(root: Uri) = query(document(root, DocumentsContract.getTreeDocumentId(root)))?.firstOrNull()

  private fun children(root: Uri, folder: Node) = query(DocumentsContract.buildChildDocumentsUriUsingTree(root, folder.id)) ?: emptyList()

  private fun isKorg(node: Node) = node.name.equals("KORG", ignoreCase = true)

  /** A card does not tell upper from lower case; the exact name wins where the folder has both. */
  private fun child(root: Uri, folder: Node, name: String) = children(root, folder).let { all ->
    all.firstOrNull { it.name == name } ?: all.firstOrNull { it.name.equals(name, ignoreCase = true) }
  }

  private fun find(root: Uri, path: String, makeFolders: Boolean = false): Node? {
    val names = path.split('/').filter { it.isNotEmpty() }.toMutableList()
    var at = top(root) ?: throw IllegalStateException("Diese Karte ist nicht mehr da.")
    if (isKorg(at)) {
      if (names.isEmpty() || !names.removeAt(0).equals("KORG", ignoreCase = true)) return null
    }
    for (name in names) {
      if (!at.dir) return null
      at = child(root, at, name) ?: if (makeFolders) make(root, at, name, Document.MIME_TYPE_DIR) else return null
    }
    return at
  }

  /** A provider may give a new file another name than asked for; the Electribe would not find that one. */
  private fun make(root: Uri, folder: Node, name: String, type: String): Node {
    val made = DocumentsContract.createDocument(files, document(root, folder.id), type, name)
      ?: throw IllegalStateException("$name ließ sich nicht anlegen.")
    val node = query(made)?.firstOrNull()
    if (node == null || node.name != name) {
      DocumentsContract.deleteDocument(files, made)
      throw IllegalStateException("$name ließ sich nicht unter diesem Namen anlegen.")
    }
    return node
  }

  private fun folderOf(path: String) = path.substringBeforeLast('/', "")

  private fun hasKorg(root: Uri) = top(root)?.let { isKorg(it) || child(root, it, "KORG")?.dir == true } == true

  private fun card(root: Uri): JSObject {
    val volume = DocumentsContract.getTreeDocumentId(root).substringBefore(':')
    val name = volumes.firstOrNull { it.uuid.equals(volume, ignoreCase = true) }?.getDescription(activity)
    return JSObject().put("root", root.toString()).put("volume", name ?: top(root)?.name ?: "SD")
  }

  /** The cards opened before that are in the phone now. A provider answers in its own ways for one that is not. */
  @Command
  fun cards(invoke: Invoke) = run(invoke) {
    val present = files.persistedUriPermissions.filter { it.isWritePermission && DocumentsContract.isTreeUri(it.uri) }
      .filter { try { hasKorg(it.uri) } catch (gone: Exception) { false } }
    JSObject().put("cards", list(present.map { card(it.uri) }))
  }

  /** Opens the system's folder picker, right in the KORG folder of the card in the phone where Android says which that is. */
  @Command
  fun add(invoke: Invoke) {
    val open = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).addFlags(ACCESS or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
    val volume = volumes.firstOrNull { it.isRemovable && it.state == Environment.MEDIA_MOUNTED }?.uuid
    if (Build.VERSION.SDK_INT >= 26 && volume != null) {
      open.putExtra(DocumentsContract.EXTRA_INITIAL_URI, DocumentsContract.buildDocumentUri(STORAGE, "$volume:KORG"))
    }
    try {
      startActivityForResult(invoke, open, "added")
    } catch (error: ActivityNotFoundException) {
      invoke.reject("Keine Dateien-App gefunden, die einen Ordner öffnen kann.")
    }
  }

  /** An empty answer: the person called it off. `korg` false: the folder is not a card's, and the app does not keep it. */
  @ActivityCallback
  fun added(invoke: Invoke, result: ActivityResult) = run(invoke) {
    val root = result.data?.data?.takeIf { result.resultCode == Activity.RESULT_OK }
    when {
      root == null -> JSObject()
      !hasKorg(root) -> JSObject().put("card", card(root)).put("korg", false)
      else -> {
        files.takePersistableUriPermission(root, ACCESS)
        JSObject().put("card", card(root)).put("korg", true)
      }
    }
  }

  @Command
  fun entries(invoke: Invoke) {
    val args = invoke.parseArgs(CardArgs::class.java)
    run(invoke) {
      val root = Uri.parse(args.root)
      val folder = if (args.path.isEmpty()) top(root) else find(root, args.path)
      val inside = when {
        folder == null || !folder.dir -> null
        args.path.isEmpty() && isKorg(folder) -> listOf(folder)
        else -> children(root, folder)
      }
      JSObject().put("found", inside != null).put("entries", list(inside.orEmpty().map {
        JSObject().put("name", it.name).put("dir", it.dir).put("size", it.size).put("modified", it.modified)
      }))
    }
  }

  /** Copies the card's file to `file`, one of the app's own. */
  @Command
  fun read(invoke: Invoke) {
    val args = invoke.parseArgs(CardArgs::class.java)
    run(invoke) {
      val root = Uri.parse(args.root)
      val from = find(root, args.path)?.takeIf { !it.dir } ?: throw IllegalStateException("${args.path} gibt es nicht.")
      val input = files.openInputStream(document(root, from.id)) ?: throw IllegalStateException("${args.path} ließ sich nicht öffnen.")
      input.use { File(args.file).outputStream().use { out -> it.copyTo(out) } }
      JSObject()
    }
  }

  /** Copies `file`, one of the app's own, over the card's file or into a new one, and makes the folders on the way. */
  @Command
  fun write(invoke: Invoke) {
    val args = invoke.parseArgs(CardArgs::class.java)
    run(invoke) {
      val root = Uri.parse(args.root)
      val name = args.path.substringAfterLast('/')
      val folder = find(root, folderOf(args.path), makeFolders = true)?.takeIf { it.dir }
        ?: throw IllegalStateException("${args.path} liegt nicht auf der Karte.")
      val there = child(root, folder, name)
      if (there?.dir == true) throw IllegalStateException("${args.path} ist keine Datei.")
      val type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.').lowercase())
      val to = document(root, (there ?: make(root, folder, name, type ?: "application/octet-stream")).id)
      val target = files.openFileDescriptor(to, "rwt") ?: throw IllegalStateException("${args.path} ließ sich nicht öffnen.")
      target.use {
        FileOutputStream(it.fileDescriptor).let { out ->
          File(args.file).inputStream().use { input -> input.copyTo(out) }
          out.fd.sync()
        }
      }
      JSObject()
    }
  }

  @Command
  fun folder(invoke: Invoke) {
    val args = invoke.parseArgs(CardArgs::class.java)
    run(invoke) {
      val root = Uri.parse(args.root)
      val into = find(root, folderOf(args.path))?.takeIf { it.dir } ?: throw IllegalStateException("${args.path} liegt nicht auf der Karte.")
      make(root, into, args.path.substringAfterLast('/'), Document.MIME_TYPE_DIR)
      JSObject()
    }
  }

  /** Gives what is at `path` the name `file`. The provider makes up another one where that is taken; it goes back then. */
  @Command
  fun rename(invoke: Invoke) {
    val args = invoke.parseArgs(CardArgs::class.java)
    run(invoke) {
      val root = Uri.parse(args.root)
      val from = find(root, args.path) ?: throw IllegalStateException("${args.path} gibt es nicht.")
      val renamed = DocumentsContract.renameDocument(files, document(root, from.id), args.file)
        ?: throw IllegalStateException("${args.path} ließ sich nicht umbenennen.")
      if (query(renamed)?.firstOrNull()?.name != args.file) {
        DocumentsContract.renameDocument(files, renamed, from.name)
        throw IllegalStateException("${args.path} ließ sich nicht in ${args.file} umbenennen.")
      }
      JSObject()
    }
  }

  /** A folder goes with all that is in it; card_folder.rs asks only for an empty one. */
  @Command
  fun remove(invoke: Invoke) {
    val args = invoke.parseArgs(CardArgs::class.java)
    run(invoke) {
      val root = Uri.parse(args.root)
      val file = find(root, args.path) ?: throw IllegalStateException("${args.path} gibt es nicht.")
      if (!DocumentsContract.deleteDocument(files, document(root, file.id))) throw IllegalStateException("${args.path} ließ sich nicht löschen.")
      JSObject()
    }
  }

  companion object {
    private const val ACCESS = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
    /** The provider of the phone's storage and cards, part of Android. */
    private const val STORAGE = "com.android.externalstorage.documents"
  }
}

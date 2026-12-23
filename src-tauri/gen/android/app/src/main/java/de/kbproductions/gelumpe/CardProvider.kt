package de.kbproductions.gelumpe

import android.database.Cursor
import android.database.MatrixCursor
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.DocumentsContract.Root
import android.provider.DocumentsProvider
import android.webkit.MimeTypeMap
import java.io.File
import java.io.FileNotFoundException

/**
 * The cards of the emulated devices in the phone's file manager. Each is the folder its service's cardstore.py keeps; while the
 * card is in the device that folder is write-protected, and here it is read-only then. A document's id is its path below the
 * card, with the device's cardId in front: Android drops an empty id from the address.
 */
class CardProvider : DocumentsProvider() {
  private fun card(device: EmulatedDevice) = device.cardFolder(context!!).canonicalFile

  private fun File.isIn(folder: File) = path.startsWith("${folder.path}/")

  override fun onCreate() = true

  private fun file(id: String): File {
    val device = EmulatedDevice.values().firstOrNull { it.cardId == id.substringBefore('/') } ?: throw FileNotFoundException(id)
    val card = card(device)
    val file = File(card, id.removePrefix(device.cardId)).canonicalFile
    if (file != card && !file.isIn(card)) throw FileNotFoundException(id)
    return file
  }

  private fun existing(id: String) = file(id).also { if (!it.exists()) throw FileNotFoundException(id) }

  /** The device whose card `file` is, or null for a file on a card. */
  private fun deviceOfCard(file: File) = file.canonicalFile.let { f -> EmulatedDevice.values().firstOrNull { card(it) == f } }

  private fun id(file: File): String {
    val f = file.canonicalFile
    val device = EmulatedDevice.values().first { f == card(it) || f.isIn(card(it)) }
    return "${device.cardId}/${f.relativeTo(card(device)).path}".removeSuffix("/")
  }

  private fun listing(parent: String) = DocumentsContract.buildChildDocumentsUri("${context!!.packageName}.card", parent)

  /** An open file manager reads the folder again. */
  private fun changed(folder: File) = context!!.contentResolver.notifyChange(listing(id(folder)), null)

  /** A name from the file manager is one name, not a path. */
  private fun child(parent: File, name: String): File {
    if (name.isEmpty() || name == "." || name == ".." || name.contains('/')) throw FileNotFoundException(name)
    return File(parent, name)
  }

  /** The name itself, or with a number when it is taken: copying a file again must not fail. */
  private fun free(file: File) = generateSequence(0) { it + 1 }
    .map { if (it == 0) file else File(file.parentFile, "${file.nameWithoutExtension} ($it)${file.extension.let { e -> if (e.isEmpty()) "" else ".$e" }}") }
    .first { !it.exists() }

  private fun type(file: File) = if (file.isDirectory) Document.MIME_TYPE_DIR else
    MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: "application/octet-stream"

  private fun add(rows: MatrixCursor, file: File) {
    val here = file.canWrite()
    val device = deviceOfCard(file)
    // renaming and deleting change the folder above, not the file
    val above = device == null && file.parentFile?.canWrite() == true
    var flags = 0
    if (file.isDirectory && here) flags = flags or Document.FLAG_DIR_SUPPORTS_CREATE
    if (file.isFile && here) flags = flags or Document.FLAG_SUPPORTS_WRITE
    if (above) flags = flags or Document.FLAG_SUPPORTS_DELETE or Document.FLAG_SUPPORTS_RENAME
    rows.newRow()
      .add(Document.COLUMN_DOCUMENT_ID, id(file))
      .add(Document.COLUMN_DISPLAY_NAME, device?.let { context!!.getString(it.cardName) } ?: file.name)
      .add(Document.COLUMN_MIME_TYPE, type(file))
      .add(Document.COLUMN_SIZE, if (file.isFile) file.length() else null)
      .add(Document.COLUMN_LAST_MODIFIED, file.lastModified())
      .add(Document.COLUMN_FLAGS, flags)
  }

  override fun queryRoots(projection: Array<out String>?): Cursor {
    val rows = MatrixCursor(projection ?: ROOTS)
    // The service makes the folder on its first start.
    for (device in EmulatedDevice.values()) if (card(device).isDirectory) rows.newRow()
      .add(Root.COLUMN_ROOT_ID, device.cardId)
      .add(Root.COLUMN_DOCUMENT_ID, device.cardId)
      .add(Root.COLUMN_TITLE, context!!.getString(device.cardName))
      .add(Root.COLUMN_ICON, R.mipmap.ic_launcher)
      .add(Root.COLUMN_FLAGS, Root.FLAG_SUPPORTS_CREATE or Root.FLAG_LOCAL_ONLY or Root.FLAG_SUPPORTS_IS_CHILD)
    return rows
  }

  override fun queryDocument(documentId: String, projection: Array<out String>?): Cursor =
    MatrixCursor(projection ?: DOCUMENTS).also { add(it, existing(documentId)) }

  override fun queryChildDocuments(parentDocumentId: String, projection: Array<out String>?, sortOrder: String?): Cursor =
    MatrixCursor(projection ?: DOCUMENTS).also { rows ->
      existing(parentDocumentId).listFiles()?.forEach { add(rows, it) }
      rows.setNotificationUri(context!!.contentResolver, listing(parentDocumentId))
    }

  override fun isChildDocument(parentDocumentId: String, documentId: String) =
    file(documentId).path.startsWith("${file(parentDocumentId).path}/")

  override fun openDocument(documentId: String, mode: String, signal: CancellationSignal?): ParcelFileDescriptor =
    ParcelFileDescriptor.open(existing(documentId), ParcelFileDescriptor.parseMode(mode))

  override fun createDocument(parentDocumentId: String, mimeType: String, displayName: String): String {
    val target = free(child(existing(parentDocumentId), displayName))
    val made = if (mimeType == Document.MIME_TYPE_DIR) target.mkdir() else target.createNewFile()
    if (!made) throw FileNotFoundException(displayName)
    changed(target.parentFile!!)
    return id(target)
  }

  override fun renameDocument(documentId: String, displayName: String): String {
    val from = existing(documentId)
    val to = child(from.parentFile!!, displayName)
    if (deviceOfCard(from) != null || to.exists() || !from.renameTo(to)) throw FileNotFoundException(displayName)
    changed(to.parentFile!!)
    return id(to)
  }

  override fun deleteDocument(documentId: String) {
    val file = existing(documentId)
    if (deviceOfCard(file) != null || !file.deleteRecursively()) throw FileNotFoundException(documentId)
    changed(file.parentFile!!)
  }

  companion object {
    private val ROOTS = arrayOf(Root.COLUMN_ROOT_ID, Root.COLUMN_DOCUMENT_ID, Root.COLUMN_TITLE, Root.COLUMN_ICON, Root.COLUMN_FLAGS)
    private val DOCUMENTS = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE,
      Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED, Document.COLUMN_FLAGS)

    fun root(packageName: String, device: EmulatedDevice) = DocumentsContract.buildRootUri("$packageName.card", device.cardId)
  }
}

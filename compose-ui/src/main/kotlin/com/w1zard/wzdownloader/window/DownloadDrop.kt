package com.w1zard.wzdownloader.window

import androidx.compose.foundation.draganddrop.dragAndDropTarget
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.draganddrop.DragAndDropEvent
import androidx.compose.ui.draganddrop.DragAndDropTarget
import androidx.compose.ui.draganddrop.awtTransferable
import java.awt.datatransfer.DataFlavor
import java.awt.datatransfer.Transferable
import java.awt.dnd.DnDConstants
import java.awt.dnd.DropTargetDropEvent
import java.io.File
import java.net.URL

internal data class DownloadDrop(val links: List<String> = emptyList(), val files: List<File> = emptyList())

private val address = Regex("""(?:https?://|ftps?://|magnet:\?|thunder://|flashget://|qqdl://|www\.)[^\s<>"'，。！？、）】\u0000]+""", RegexOption.IGNORE_CASE)
private val anchor = Regex("""<a\b[^>]*?\bhref\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>]+))""", RegexOption.IGNORE_CASE)

private fun urlsIn(text: String): List<String> = address.findAll(text).map { match ->
    val link = match.value.trimEnd('.', ',', ';', '!', ']', '》')
    if (link.startsWith("www.", true)) "https://$link" else link
}.distinct().toList()

// Some browsers supply a virtual .url file and the page title alongside the actual URI.
// Read the native data during the drop, before the source invalidates the Transferable.
internal fun readDownloadDrop(transfer: Transferable): DownloadDrop {
    val flavors = transfer.transferDataFlavors
    fun text(flavor: DataFlavor) = runCatching {
        flavor.getReaderForText(transfer).use { it.readText().take(2 * 1024 * 1024) }
    }.getOrNull().orEmpty()

    for (flavor in flavors) {
        val links = when {
            flavor.isMimeTypeEqual("text/uri-list") -> text(flavor).lineSequence()
                .filterNot { it.trimStart().startsWith('#') }.flatMap { urlsIn(it) }.distinct().toList()
            flavor.isMimeTypeEqual("text/x-moz-url") -> urlsIn(text(flavor).lineSequence().first())
            flavor.representationClass == URL::class.java -> runCatching {
                urlsIn((transfer.getTransferData(flavor) as URL).toExternalForm())
            }.getOrDefault(emptyList())
            else -> continue
        }
        if (links.isNotEmpty()) return DownloadDrop(links)
    }
    for (flavor in flavors.filter { it == DataFlavor.stringFlavor || it.isMimeTypeEqual("text/plain") }) {
        val links = urlsIn(text(flavor))
        if (links.isNotEmpty()) return DownloadDrop(links)
    }
    for (flavor in flavors.filter { it.isMimeTypeEqual("text/html") }) {
        val links = anchor.findAll(text(flavor)).flatMap { match ->
            val href = match.groupValues.drop(1).first { it.isNotEmpty() }
            urlsIn(href.replace("&amp;", "&", true).replace("&#38;", "&"))
        }.distinct().toList()
        if (links.isNotEmpty()) return DownloadDrop(links)
    }
    val files = runCatching {
        (transfer.getTransferData(DataFlavor.javaFileListFlavor) as? List<*>)?.filterIsInstance<File>()
    }.getOrNull().orEmpty()
    return DownloadDrop(files = files)
}

@OptIn(ExperimentalComposeUiApi::class)
@Composable
internal fun Modifier.downloadDropTarget(
    hover: (Boolean) -> Unit = {},
    accept: (DownloadDrop) -> Boolean
): Modifier {
    val onHover by rememberUpdatedState(hover)
    val onInput by rememberUpdatedState(accept)
    val target = remember {
        object : DragAndDropTarget {
            override fun onEntered(event: DragAndDropEvent) = onHover(true)
            override fun onExited(event: DragAndDropEvent) = onHover(false)
            override fun onEnded(event: DragAndDropEvent) = onHover(false)
            override fun onDrop(event: DragAndDropEvent): Boolean {
                onHover(false)
                val native = event.nativeEvent as? DropTargetDropEvent ?: return false
                // Never let a drag from an editor move or delete the original selection.
                if (native.dropAction == DnDConstants.ACTION_MOVE) {
                    if (native.sourceActions and DnDConstants.ACTION_COPY == 0) return false
                    native.acceptDrop(DnDConstants.ACTION_COPY)
                }
                return onInput(readDownloadDrop(event.awtTransferable))
            }
        }
    }
    return dragAndDropTarget(shouldStartDragAndDrop = { event ->
        event.awtTransferable.transferDataFlavors.any { flavor ->
            flavor.isFlavorTextType || flavor.representationClass == URL::class.java ||
                flavor == DataFlavor.javaFileListFlavor
        }
    }, target = target)
}

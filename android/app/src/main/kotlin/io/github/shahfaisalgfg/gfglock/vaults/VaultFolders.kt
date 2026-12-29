// VaultFolders.kt - the folders vaults live in: finding them in a location, moving one to another, and
// deleting one. Kept apart from Android so it can be tested.

package io.github.shahfaisalgfg.gfglock.vaults

import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import io.github.shahfaisalgfg.gfglock.format.vault.VaultException
import io.github.shahfaisalgfg.gfglock.format.vault.VaultHeader
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.security.DigestOutputStream
import java.security.MessageDigest

object VaultFolders {
    /** Where a copy is made before it is checked; a leading dot keeps [find] from taking it for a vault. */
    private const val MOVING = ".gfglock-moving"
    private const val SPACE_MARGIN = 16L * 1024 * 1024
    private val PARTS = setOf("data", "inbox", "undo", "previews") // the last is made by gfgLock on a PC
    private val FILES = listOf(VaultHeader.VAULT_FILE, "index.gfgvi")

    /** The first free "Vault N" in [location]. A locked vault's name is sealed, so its folder doesn't say it either. */
    fun free(location: File): File = generateSequence(1) { it + 1 }.map { File(location, "Vault $it") }.first { !it.exists() }

    /** The vault folders in [location], or [location] itself when it is one. */
    fun find(location: File): List<File> =
        if (Vault.isVault(location)) {
            listOf(location)
        } else {
            location.listFiles().orEmpty().filter { !it.name.startsWith(".") && Vault.isVault(it) }.sortedBy { it.name }
        }

    /** Whether [file] is in a vault's folder, so one of its own encrypted files. */
    fun holds(file: File): Boolean = generateSequence(file.absoluteFile.parentFile) { it.parentFile }.any(Vault::isVault)

    /**
     * Delete a vault's own files, and its folder when nothing else is in it (the user may keep other
     * files beside a vault they added). The header goes last, so an interrupted delete still shows
     * as a vault. Returns false when some of it stayed.
     */
    fun delete(folder: File): Boolean {
        PARTS.forEach { File(folder, it).deleteRecursively() }
        val files = folder.listFiles().orEmpty().filter { file -> file.isFile && FILES.any { file.name.startsWith(it) } }
        files.sortedBy { it.name in VaultHeader.NAMES }.forEach { it.delete() }
        if (folder.list()?.isEmpty() == true) folder.delete()
        return !Vault.isVault(folder) && PARTS.none { File(folder, it).exists() }
    }

    /**
     * Put a vault into a new folder in [location] and return it. On the same storage the folder is
     * renamed; otherwise it is copied and every byte read back and compared, and the original stays:
     * the caller deletes it once the new folder is on record. [rename] is for tests, where every
     * folder is on one storage.
     */
    fun move(folder: File, location: File, rename: (File, File) -> Boolean = File::renameTo): File {
        if (!location.isDirectory && !location.mkdirs()) throw VaultException("Can't write to ${location.name}")
        val target = free(location)
        if (rename(folder, target)) return target
        val size = folder.walkTopDown().filter { it.isFile }.sumOf { it.length() }
        if (location.usableSpace < size + SPACE_MARGIN) throw VaultException("Not enough space in ${location.name}")
        val copy = File(location, "$MOVING-${folder.name}")
        copy.deleteRecursively()
        try {
            copyChecked(folder, copy)
            if (!copy.renameTo(target)) throw IOException("${target.name} can't be made")
        } catch (error: Exception) {
            copy.deleteRecursively()
            throw error
        }
        return target
    }

    private fun copyChecked(from: File, to: File) {
        if (!to.isDirectory && !to.mkdirs()) throw IOException("${to.name} can't be made")
        for (file in from.listFiles() ?: throw IOException("${from.name} can't be read")) {
            val target = File(to, file.name)
            if (file.isDirectory) {
                copyChecked(file, target)
            } else {
                val digest = MessageDigest.getInstance("SHA-256")
                FileOutputStream(target).use { out ->
                    file.inputStream().use { it.copyTo(DigestOutputStream(out, digest)) }
                    out.fd.sync()
                }
                if (!MessageDigest.isEqual(digest.digest(), digestOf(target))) throw IOException("${file.name} wasn't copied correctly")
            }
        }
    }

    private fun digestOf(file: File): ByteArray {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(1 shl 16)
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                digest.update(buffer, 0, n)
            }
        }
        return digest.digest()
    }
}

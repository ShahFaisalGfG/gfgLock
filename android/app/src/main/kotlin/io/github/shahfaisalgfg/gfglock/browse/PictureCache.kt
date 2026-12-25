// PictureCache.kt - the small pictures made for files, kept in memory so each is made once. The phone's
// files share one; each unlocked vault has its own, which goes when the vault locks.

package io.github.shahfaisalgfg.gfglock.browse

import android.util.LruCache
import androidx.compose.ui.graphics.ImageBitmap

/** The newest pictures, up to 8 MB of them. */
class PictureCache : LruCache<String, ImageBitmap>(8 * 1024 * 1024) {
    override fun sizeOf(key: String, value: ImageBitmap) = value.width * value.height * 4
}

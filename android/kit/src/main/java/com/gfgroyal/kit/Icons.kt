package com.gfgroyal.kit

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.dp

/** The icons the gfgRoyal apps share, so one meaning looks the same in each: round lines, with no sharp corner. */
object GfgIcons {
    /** A gear with soft teeth. */
    val Settings by lineIcon("Settings",
        "M9.1 5.1Q9.8 4.8 9.9 3.4Q10.1 1.9 12 1.9Q13.9 1.9 14.1 3.4Q14.2 4.8 14.9 5.1Q15.5 5.4 16.6 4.4Q17.8 3.5 19.2 4.8Q20.5 6.2 19.6 7.4" +
        "Q18.6 8.5 18.9 9.1Q19.2 9.8 20.6 9.9Q22.1 10.1 22.1 12Q22.1 13.9 20.6 14.1Q19.2 14.2 18.9 14.9Q18.6 15.5 19.6 16.6Q20.5 17.8 19.2 19.2" +
        "Q17.8 20.5 16.6 19.6Q15.5 18.6 14.9 18.9Q14.2 19.2 14.1 20.6Q13.9 22.1 12 22.1Q10.1 22.1 9.9 20.6Q9.8 19.2 9.1 18.9Q8.5 18.6 7.4 19.6" +
        "Q6.2 20.5 4.8 19.2Q3.5 17.8 4.4 16.6Q5.4 15.5 5.1 14.9Q4.8 14.2 3.4 14.1Q1.9 13.9 1.9 12Q1.9 10.1 3.4 9.9Q4.8 9.8 5.1 9.1" +
        "Q5.4 8.5 4.4 7.4Q3.5 6.2 4.8 4.8Q6.2 3.5 7.4 4.4Q8.5 5.4 9.1 5.1zM12 9.2a2.8 2.8 0 1 1 0 5.6a2.8 2.8 0 1 1 0-5.6z")
    val Lock by lineIcon("Lock", LOCK + "M8 10.5V7a4 4 0 0 1 8 0v3.5")
    val LockOpen by lineIcon("Lock open", LOCK + "M8 10.5V7a4 4 0 0 1 7.6-1.7")
    val Shield by lineIcon("Shield", SHIELD)
    /** A shield with an i. */
    val Privacy by lineIcon("Privacy", SHIELD + "M12 11.6v4M12 8.2h.01")
    val File by lineIcon("File", SHEET)
    val Document by lineIcon("Document", SHEET + "M9 13h6M9 16.8h3.5")
    val Pdf by lineIcon("Pdf", FRAME,
        detail = "M6.4 14.4V9.6h1.1a1.5 1.5 0 0 1 0 3H6.4M10.9 9.6h.6a2.4 2.4 0 0 1 0 4.8h-.6zM17.8 9.6h-2.2v4.8M15.6 12h1.8")
    val Folder by lineIcon("Folder", FOLDER)
    val FolderAdd by lineIcon("Folder add", FOLDER + "M12 10.8v5M9.5 13.3h5")
    /** A zipped folder. */
    val Archive by lineIcon("Archive", FOLDER + "M15.5 11h.01M15.5 13.7h.01M15.5 16.3h.01")
    val Image by lineIcon("Image",
        "M6 4h12a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3zM8.5 9h.01M3.5 17.6l3.9-3.7a2 2 0 0 1 2.7 0l6.4 6" +
        "M13.8 17l1.6-1.5a2 2 0 0 1 2.7 0l2.6 2.4")
    /** A clapperboard. */
    val Video by lineIcon("Video", FRAME + "M3.5 10h17M9 5.3L7.4 9.7M15.2 5.3l-1.6 4.4")
    /** A note. */
    val Music by lineIcon("Music", "M12.5 16.5a3.5 3.5 0 1 1-7 0a3.5 3.5 0 1 1 7 0zV5.6a1.6 1.6 0 0 1 2-1.5l2.6.7a1.9 1.9 0 0 1 1.4 1.8")
    val Info by lineIcon("Info", RING + "M12 11.5v4.7M12 7.9h.01")
    val Error by lineIcon("Error", RING + "M12 7.5v5.2M12 16.2h.01")
    val Warning by lineIcon("Warning", "M10.3 4.6a2 2 0 0 1 3.4 0l7.3 12.3a2 2 0 0 1-1.7 3H4.7a2 2 0 0 1-1.7-3zM12 9.5v4M12 16.6h.01")
    /** A pencil. */
    val Edit by lineIcon("Edit",
        "M4.4 18.3l.6-3a2 2 0 0 1 .5-1L15.2 4.6a2 2 0 0 1 2.8 0l1.4 1.4a2 2 0 0 1 0 2.8L9.7 18.5a2 2 0 0 1-1 .5l-3 .6a1.1 1.1 0 0 1-1.3-1.3z" +
        "M13.3 6.6l4.1 4.1")
    /** A bin. */
    val Delete by lineIcon("Delete",
        "M4.5 7h15M9 7V5.7A1.7 1.7 0 0 1 10.7 4h2.6A1.7 1.7 0 0 1 15 5.7V7M6.3 7l.7 10.6A2.6 2.6 0 0 0 9.6 20h4.8a2.6 2.6 0 0 0 2.6-2.4L17.7 7" +
        "M10.3 11v5M13.7 11v5")
    val Copy by lineIcon("Copy",
        "M10.5 8h7a2.5 2.5 0 0 1 2.5 2.5v7a2.5 2.5 0 0 1-2.5 2.5h-7A2.5 2.5 0 0 1 8 17.5v-7A2.5 2.5 0 0 1 10.5 8z" +
        "M4.9 15.6A2.5 2.5 0 0 1 4 13.7V6.5A2.5 2.5 0 0 1 6.5 4h7.2a2.5 2.5 0 0 1 1.9.9")
    val Share by lineIcon("Share",
        "M20.5 5.5a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0zM8.5 12a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0z" +
        "M20.5 18.5a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0zM8.2 10.8l7.6-4.1M8.2 13.2l7.6 4.1")
    val OpenOutside by lineIcon("Open outside",
        "M14 4h4.5A1.5 1.5 0 0 1 20 5.5V10M19.5 4.5l-8 8M10 5H7a3 3 0 0 0-3 3v9a3 3 0 0 0 3 3h9a3 3 0 0 0 3-3v-3")
    /** An arrow into a tray. */
    val Download by lineIcon("Download", "M12 4v10.5m0 0-4-4M12 14.5l4-4M5 17a3 3 0 0 0 3 3h8a3 3 0 0 0 3-3")
    /** An eye. */
    val Visible by lineIcon("Visible",
        "M2.8 12.9a2 2 0 0 1 0-1.8C4.7 7.6 8.1 5.5 12 5.5s7.3 2.1 9.2 5.6a2 2 0 0 1 0 1.8c-1.9 3.5-5.3 5.6-9.2 5.6s-7.3-2.1-9.2-5.6z" +
        "M12 9.2a2.8 2.8 0 1 1 0 5.6a2.8 2.8 0 1 1 0-5.6z")
    /** An eye struck out. */
    val Hidden by lineIcon("Hidden",
        "M10 5.7a10.5 10.5 0 0 1 2-.2c3.9 0 7.3 2.1 9.2 5.6a2 2 0 0 1 0 1.8a11 11 0 0 1-2 2.6" +
        "M6.5 7.2a10.8 10.8 0 0 0-3.7 3.9a2 2 0 0 0 0 1.8c1.9 3.5 5.3 5.6 9.2 5.6a10.4 10.4 0 0 0 4.8-1.2M9.9 9.9a3 3 0 0 0 4.2 4.2" +
        "M4 4l16 16")
    val SelectAll by lineIcon("Select all",
        "M4 8V6.5A2.5 2.5 0 0 1 6.5 4H8M16 4h1.5A2.5 2.5 0 0 1 20 6.5V8M20 16v1.5a2.5 2.5 0 0 1-2.5 2.5H16M8 20H6.5A2.5 2.5 0 0 1 4 17.5V16" +
        "M8.5 12.2l2.4 2.4 4.6-4.9")
    /** Four rounded squares. */
    val Grid by lineIcon("Grid",
        "M4 6a2 2 0 0 1 2-2h2.5a2 2 0 0 1 2 2v2.5a2 2 0 0 1-2 2h-2.5a2 2 0 0 1-2-2z" +
        "M13.5 6a2 2 0 0 1 2-2h2.5a2 2 0 0 1 2 2v2.5a2 2 0 0 1-2 2h-2.5a2 2 0 0 1-2-2z" +
        "M4 15.5a2 2 0 0 1 2-2h2.5a2 2 0 0 1 2 2v2.5a2 2 0 0 1-2 2h-2.5a2 2 0 0 1-2-2z" +
        "M13.5 15.5a2 2 0 0 1 2-2h2.5a2 2 0 0 1 2 2v2.5a2 2 0 0 1-2 2h-2.5a2 2 0 0 1-2-2z")
    val List by lineIcon("List", "M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01M9 6.5h11M9 12h11M9 17.5h11")
    val Fingerprint by lineIcon("Fingerprint", "",
        detail = "M12 10.8v3.4a10 10 0 0 1-1.4 5.3M8.5 14v-3.2a3.5 3.5 0 0 1 7 0V14a14 14 0 0 1-1 5.2M5.2 15.5a12 12 0 0 0 .1-1.5v-3.2a6.7 6.7 0 0 1 10.5-5.5M18.3 8.5a6.7 6.7 0 0 1 .4 2.3V14a18 18 0 0 1-.2 2.8")
    val Code by lineIcon("Code", "M8.5 7l-4.3 4.3a1 1 0 0 0 0 1.4L8.5 17M15.5 7l4.3 4.3a1 1 0 0 1 0 1.4L15.5 17")
    val Bug by lineIcon("Bug",
        "M12 20a4.8 4.8 0 0 1-4.8-4.8v-2.7a4.8 4.8 0 0 1 9.6 0v2.7A4.8 4.8 0 0 1 12 20zM9.2 8.4a2.8 2.8 0 0 1 5.6 0M3.8 13.7h3.4M16.8 13.7h3.4" +
        "M4.8 8l2.9 2.1M19.2 8l-2.9 2.1M4.8 19.2l2.9-1.9M19.2 19.2l-2.9-1.9M12 12v4")
    val Phone by lineIcon("Phone",
        "M9.5 3h5A2.5 2.5 0 0 1 17 5.5v13a2.5 2.5 0 0 1-2.5 2.5h-5A2.5 2.5 0 0 1 7 18.5v-13A2.5 2.5 0 0 1 9.5 3zM11.5 17.7h1")
    /** A memory card. */
    val Card by lineIcon("Card",
        "M10.2 3H16a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3V8.9a3 3 0 0 1 .7-1.9l2.2-2.9A3 3 0 0 1 10.2 3zM10 8v1.5M13 7v2.5M16 7v2.5")
    /** Android's robot. */
    val App by lineIcon("App",
        "M5.5 17.5a1.5 1.5 0 0 1-1.5-1.7a8 8 0 0 1 16 0a1.5 1.5 0 0 1-1.5 1.7zM7.5 9.2L6 6.7M16.5 9.2L18 6.7M9 14h.01M15 14h.01")
}

/** Shapes that several icons are drawn from. */
const val FRAME = "M6 5h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V8a3 3 0 0 1 3-3z"
const val RING = "M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18z"
const val SHIELD = "M11 3.9a2.6 2.6 0 0 1 2 0l4.6 1.8a2.3 2.3 0 0 1 1.4 2.1v4c0 3.7-2.4 6.7-5.8 8.3a2.8 2.8 0 0 1-2.4 0c-3.4-1.6-5.8-4.6-5.8-8.3v-4a2.3 2.3 0 0 1 1.4-2.1z"
private const val LOCK = "M7.5 10.5h9a2.5 2.5 0 0 1 2.5 2.5v5.5a2.5 2.5 0 0 1-2.5 2.5h-9a2.5 2.5 0 0 1-2.5-2.5V13a2.5 2.5 0 0 1 2.5-2.5zM12 15v1.5"
private const val FOLDER = "M3 8a3 3 0 0 1 3-3h2.7a2 2 0 0 1 1.5.7l1 1.1a2 2 0 0 0 1.5.7H18a3 3 0 0 1 3 3V16a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3z"
private const val SHEET = "M8 3h5.2a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V18a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3zM13.5 3.3V7a1.6 1.6 0 0 0 1.6 1.6h3.7"

/** An icon of round lines on a 24 by 24 field, made when it is first shown; [detail] is drawn in thinner lines. */
fun lineIcon(name: String, path: String, line: Float = 2f, detail: String = "", filled: Boolean = false): Lazy<ImageVector> = lazy {
    ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f).apply {
        listOf(path to line, detail to 1.6f).filter { it.first.isNotEmpty() }.forEach { (shape, width) ->
            addPath(PathParser().parsePathString(shape).toNodes(), fill = if (filled) SolidColor(Color.Black) else null,
                stroke = SolidColor(Color.Black), strokeLineWidth = width, strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round)
        }
    }.build()
}

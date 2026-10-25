package app.reed

import app.reed.data.LibraryStore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.File

/** Same scenarios as the desktop store tests: the user's anatomy/physiology example and file ownership. */
@RunWith(RobolectricTestRunner::class)
class LibraryStoreTest {
    private val base = TestSupport.createTempDir()
    private val root = File(base, "library")
    private val outside = File(base, "outside").apply { mkdirs() }
    private fun store() = LibraryStore(root, File(base, "library.json"))
    private fun lecture(n: Int) = File(outside, "Lecture $n.pdf").apply { writeText("pdf $n") }.path
    private fun names(s: LibraryStore, id: String) =
        s.folder(id)!!.columns.map { c -> c.groups.map { g -> g.title to g.items.map { File(it).nameWithoutExtension.replace("Lecture ", "L") } } }


    /** What the tablet's storage refuses in a name becomes a look-alike (the same swap as the computer's sync). */
    @Test fun namesTheTabletCantStoreGetLookAlikes() {
        assertEquals("lec 1\uA789 the approach.pdf", LibraryStore.safeFileName("lec 1: the approach.pdf"))
        assertEquals("why\uFF1F \uFF0Areally\uFF0A \uFF02x\uFF02 \uFF1Ca\uFF1E\uFF5Cb\uFF3Cc.pdf", LibraryStore.safeFileName("why? *really* \"x\" <a>|b\\c.pdf"))
        assertEquals("plain.pdf", LibraryStore.safeFileName("plain.pdf"))
        assertEquals("tabhere.pdf", LibraryStore.safeFileName("tab\there.pdf"))
    }

    @Test fun anatomyPhysiologyExample() {
        val s = store()
        val f = s.addFolder("Medicine", emoji = "🫀")
        s.placeFiles(f.id, (1..11).map(::lecture))
        assertEquals(11, s.files(f).size)
        assertTrue("files are copied into the folder", s.files(f).all { it.startsWith(File(root, "Medicine").path) })
        assertTrue("originals stay", File(outside, "Lecture 1.pdf").exists())
        s.renameGroup(f.id, 0, 0, "anatomy")
        val gp = s.addGroup(f.id, 0, "physiology")
        val inFolder = s.files(f)
        s.placeFiles(f.id, inFolder.subList(4, 11), 0, gp, 0)
        assertEquals(listOf(listOf("anatomy" to (1..4).map { "L$it" }, "physiology" to (5..11).map { "L$it" })), names(s, f.id))
        // move L11 to the top of anatomy's second slot, then a group to a new column, then reorder columns
        s.placeFiles(f.id, listOf(s.files(f).last()), 0, 0, 1)
        assertEquals(listOf("L1", "L11", "L2", "L3", "L4"), names(s, f.id)[0][0].second)
        val c2 = s.addColumn(f.id, "Exam")
        s.moveGroup(f.id, 0, 1, c2, 0)
        s.moveColumn(f.id, 1, 0)
        assertEquals(listOf("Exam", ""), s.folder(f.id)!!.columns.map { it.title })
        // reload from disk
        val again = store()
        assertEquals(names(s, f.id), names(again, f.id))
    }

    @Test fun sameFileTwiceIsNotDuplicated() {
        val s = store()
        val f = s.addFolder("A")
        val p = lecture(1)
        s.placeFiles(f.id, listOf(p)); s.placeFiles(f.id, listOf(p))
        assertEquals(1, s.files(f).size)
        File(outside, "other").mkdirs()
        val different = File(outside, "other/Lecture 1.pdf").apply { writeText("different") }.path
        s.placeFiles(f.id, listOf(different))
        assertEquals(listOf("Lecture 1.pdf", "Lecture 1 (2).pdf"), s.files(f).map { File(it).name })
    }

    @Test fun deletingRemovesFilesButNeverOutsideTheLibrary() {
        val s = store()
        val f = s.addFolder("A")
        s.placeFiles(f.id, listOf(lecture(1), lecture(2)))
        val (a, b) = s.files(f)
        s.deleteFile(f.id, a)
        assertFalse(File(a).exists())
        val outsider = lecture(9)
        s.folder(f.id)!!.columns[0].groups[0].items += outsider
        s.deleteFile(f.id, outsider)
        assertTrue("never deletes outside the library", File(outsider).exists())
        s.placeFiles(f.id, listOf(b), 0, s.addGroup(f.id, 0, "keep"))
        // positions shift when an emptied untitled group is tidied away, so look the group up again (as the UI does)
        val g = s.folder(f.id)!!.columns[0].groups.indexOfFirst { it.title == "keep" }
        s.deleteGroup(f.id, 0, g, keepFiles = true)
        assertTrue(File(b).exists())
        s.deleteFolder(f.id)
        assertFalse(File(b).exists())
        assertTrue(s.folders.isEmpty())
    }

    @Test fun renamingAFolderRenamesItsDirectory() {
        val s = store()
        val changes = mutableListOf<LibraryStore.PathChange>()
        s.onPathsChanged = { changes += it }
        val f = s.addFolder("Cardio")
        s.placeFiles(f.id, listOf(lecture(1)))
        changes.clear()
        s.updateFolder(f.id, "Cardiology", f.color, "🫀")
        assertTrue(File(root, "Cardiology/Lecture 1.pdf").exists())
        assertFalse(File(root, "Cardio").exists())
        assertEquals(1, changes.size)
        assertTrue(s.files(f).single().endsWith("Cardiology/Lecture 1.pdf"))
    }

    @Test fun filesAndFoldersAddedByHandAreAdopted() {
        val s = store()
        val f = s.addFolder("A")
        File(root, "A/handmade.pdf").writeText("x")
        File(root, "A/.hidden.pdf").writeText("x")
        File(root, "A/notes.txt").writeText("x")
        File(root, "Surgery").mkdirs(); File(root, "Surgery/s1.epub").writeText("x")
        s.sync()
        assertEquals(listOf("handmade.pdf"), s.files(s.folder(f.id)!!).map { File(it).name })
        assertEquals(listOf("A", "Surgery"), s.folders.map { it.name })
    }

    /** Desktop reed's folders and groups, sent over by a computer, rearrange the tablet's library. */
    @Test fun importLayoutFromDesktop() {
        val s = store()
        val f = s.addFolder("Internal medicine", emoji = "🫀")
        s.placeFiles(f.id, listOf(lecture(1), lecture(2)))
        s.renameGroup(f.id, 0, 0, "cardio")
        s.renameColumn(f.id, 0, "Column 1")
        val kept = s.files(f)
        // the computer copied lectures 3 and 4 straight into the folder, plus an extra folder's file
        File(root, "Internal medicine/Lecture 3.pdf").writeText("pdf 3")
        File(root, "Internal medicine/Lecture 4.pdf").writeText("pdf 4")
        File(root, "surgery").mkdirs(); File(root, "surgery/thyroid.pdf").writeText("x")
        val plan = org.json.JSONObject("""{"folders": [
            {"name": "Internal medicine", "dir": "Internal medicine", "columns": [
                {"title": "theory", "groups": [{"title": "cardio", "items": ["Lecture 1.pdf", "Lecture 2.pdf", "Lecture 3.pdf", "Lecture 4.pdf"]},
                                               {"title": "endocrine", "items": []}]},
                {"title": "practical", "groups": [{"title": "files", "items": ["missing.pdf"]}]}]},
            {"name": "surgery", "dir": "surgery", "emoji": "🔧", "columns": [{"title": "theory", "groups": [{"title": "", "items": ["thyroid.pdf"]}]}]}]}""")
        s.importLayout(plan)
        assertEquals(listOf(listOf("cardio" to listOf("L1", "L2", "L3", "L4"), "endocrine" to listOf()), listOf("files" to listOf())), names(s, f.id))
        assertEquals(listOf("theory", "practical"), s.folder(f.id)!!.columns.map { it.title })
        assertEquals("the tablet's own name and emoji stay", "🫀", s.folder(f.id)!!.emoji)
        assertEquals("files already there keep their exact paths", kept, s.files(f).take(2))
        val surgery = s.folders.first { it.name == "surgery" }
        assertEquals(1, s.files(surgery).size)
        // and it's all saved
        assertEquals(names(s, f.id), names(store(), f.id))
    }
}

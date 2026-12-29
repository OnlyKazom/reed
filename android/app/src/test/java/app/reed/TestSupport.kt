package app.reed

import java.io.File

/** Copies a bundled sample document to a temp file (MuPDF opens files by path). */
object TestSupport {
    fun sample(name: String, dir: File = createTempDir()): File {
        val stream = javaClass.classLoader!!.getResourceAsStream("samples/$name") ?: error("missing sample $name")
        val out = File(dir, name)
        stream.use { input -> out.outputStream().use { input.copyTo(it) } }
        return out
    }

    fun createTempDir(): File = java.nio.file.Files.createTempDirectory("reed-test").toFile()

    /** Where screenshots made by tests go, for a human to look at. */
    val shots: File = File(System.getProperty("user.dir"), "build/test-shots").apply { mkdirs() }
}

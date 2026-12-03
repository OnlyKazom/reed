package app.reed

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** A tablet that was paired with the computer itself (before the home server) is asked to log in instead. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SyncMigrationTest {
    private val context: Context = ApplicationProvider.getApplicationContext()

    @Test fun anOldPairingWithTheComputerIsForgotten() {
        AppData.forgetForTests(); AppData.accessForTests = null
        val prefs = context.getSharedPreferences("reed", Context.MODE_PRIVATE)
        prefs.edit().clear().putString("sync_token", "ab".repeat(32)).putString("sync_server", "pc").putString("sync_server_name", "cachyos")
            .putString("sync_host", "192.168.10.115").putInt("sync_port", 47121).commit()
        val sync = AppData.get(context).sync
        assertFalse(sync.loggedIn)
        assertNull(sync.serverName)
        assertNull(prefs.getString("sync_token", null))
        assertTrue("the device id stays", prefs.getString("sync_device", null) != null)
        AppData.forgetForTests()
    }
}

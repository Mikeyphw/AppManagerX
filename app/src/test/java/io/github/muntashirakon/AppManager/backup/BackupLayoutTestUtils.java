// SPDX-License-Identifier: GPL-3.0-or-later

package io.github.muntashirakon.AppManager.backup;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.io.IOException;

import io.github.muntashirakon.AppManager.backup.struct.BackupMetadataV5;
import io.github.muntashirakon.AppManager.settings.Prefs;
import io.github.muntashirakon.io.Path;

/** Assertions for a fresh test volume using Oyokanri's per-package v5 layout. */
public final class BackupLayoutTestUtils {
    private BackupLayoutTestUtils() {}

    public static BackupItems.BackupItem findSingleV5Backup(String packageName, String backupName,
                                                            int userId) throws IOException {
        Path base = Prefs.Storage.getAppManagerDirectory();
        // A new v5 backup must not use the legacy global UUID directory.
        assertFalse("Unexpected legacy backup directory", base.hasFile(BackupItems.BACKUP_DIRECTORY));
        Path packageDir = base.findFile(packageName);
        assertTrue(packageDir.isDirectory());
        Path[] paths = packageDir.listFiles();
        // Include staging files in the count, so an uncommitted or leaked backup fails.
        assertEquals("Expected exactly one committed backup", 1, paths.length);
        Path path = paths[0];
        assertTrue(path.isDirectory());
        String directoryName = path.getName();
        String userSuffix = userId == 0 ? "" : "_u" + userId;
        if (backupName == null) {
            assertTrue("Expected a readable timestamp: " + directoryName,
                    directoryName.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}" + userSuffix));
        } else {
            assertEquals(backupName + userSuffix, directoryName);
        }
        String relativeDir = packageName + "/" + directoryName;
        BackupItems.BackupItem item = BackupItems.findBackupItem(relativeDir);
        assertTrue(item.isV5AndUp());
        assertEquals(relativeDir, item.getRelativeDir());
        assertEquals(path.getUri(), item.getBackupPath().getUri());
        BackupMetadataV5 metadata = item.getMetadata();
        assertEquals(packageName, metadata.metadata.packageName);
        assertEquals(backupName, metadata.metadata.backupName);
        assertEquals(userId, metadata.info.userId);
        return item;
    }
}

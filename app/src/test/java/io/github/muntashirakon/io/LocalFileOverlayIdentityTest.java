// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.io;

import android.os.Build;
import android.os.UserHandleHidden;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;

import java.io.File;

import static org.junit.Assert.assertArrayEquals;

@RunWith(RobolectricTestRunner.class)
public class LocalFileOverlayIdentityTest {
    @Test
    public void privateDirectoryOverlayUsesActualVariantId() {
        String[] expected = {io.github.muntashirakon.AppManager.BuildConfig.APPLICATION_ID};
        int userId = UserHandleHidden.myUserId();
        for (String path : new String[]{"/data/data", "/data/misc/user",
                "/data/misc/profiles/cur", "/data/user/" + userId}) {
            assertArrayEquals(path, expected, LocalFileOverlay.listChildren(new File(path)));
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            assertArrayEquals(expected, LocalFileOverlay.listChildren(new File("/data/user_de/" + userId)));
        }
    }
}

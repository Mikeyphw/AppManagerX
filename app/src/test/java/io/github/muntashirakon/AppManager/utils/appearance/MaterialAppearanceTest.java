// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.utils.appearance;

import android.app.Application;
import android.content.Context;
import android.content.SharedPreferences;

import androidx.appcompat.app.AppCompatDelegate;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import io.github.muntashirakon.AppManager.fonts.ColorPrefs;
import io.github.muntashirakon.AppManager.main.MainLayoutPrefs;
import io.github.muntashirakon.AppManager.utils.AppPref;
import io.github.muntashirakon.dialog.DialogAppearance;

import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(application = Application.class)
public class MaterialAppearanceTest {
    @Test
    public void legacyMigrationAndSkinSwitchPreserveOriginalOverrides() {
        Context context = RuntimeEnvironment.getApplication();
        SharedPreferences store = context.getSharedPreferences(MaterialAppearance.PREF_FILE, Context.MODE_PRIVATE);
        store.edit().remove(MaterialAppearance.ORIGINAL).remove(MaterialAppearance.NIGHT)
                .remove(MaterialAppearance.BLACK).apply();
        AppPref.set(AppPref.PrefKey.PREF_APP_THEME_INT, AppCompatDelegate.MODE_NIGHT_NO);
        AppPref.set(AppPref.PrefKey.PREF_APP_THEME_CUSTOM_INT, 1);
        ColorPrefs.setColor(context, ColorPrefs.LABEL_USER, 0xff123456);
        boolean rows = MainLayoutPrefs.useCompactRows(context);
        boolean toolbar = MainLayoutPrefs.useCompactToolbar(context);
        boolean pane = MainLayoutPrefs.useMaterialPane(context);
        boolean dialogs = DialogAppearance.isEnabled(context);
        MaterialAppearance.migrate(context);
        assertFalse(MaterialAppearance.prefersOriginal(context));
        assertEquals(AppCompatDelegate.MODE_NIGHT_NO, MaterialAppearance.requestedNightMode(context));
        assertTrue(MaterialAppearance.prefersBlack(context));
        MaterialAppearance.setOriginal(context, true);
        assertEquals(AppCompatDelegate.MODE_NIGHT_YES, MaterialAppearance.effectiveNightMode(context));
        assertEquals(0xff123456, ColorPrefs.getColor(context, ColorPrefs.LABEL_USER));
        MaterialAppearance.setNightMode(context, AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM);
        MaterialAppearance.setBlack(context, false);
        MaterialAppearance.setOriginal(context, false);
        MaterialAppearance.migrate(context);
        assertFalse(MaterialAppearance.prefersOriginal(context));
        assertEquals(AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM, MaterialAppearance.requestedNightMode(context));
        assertFalse(MaterialAppearance.prefersBlack(context));
        assertEquals(0xff123456, ColorPrefs.getStoredColor(context, ColorPrefs.LABEL_USER));
        assertEquals(rows, MainLayoutPrefs.useCompactRows(context));
        assertEquals(toolbar, MainLayoutPrefs.useCompactToolbar(context));
        assertEquals(pane, MainLayoutPrefs.useMaterialPane(context));
        assertEquals(dialogs, DialogAppearance.isEnabled(context));
        MaterialAppearance.setOriginal(context, true);
        assertEquals(0xff123456, ColorPrefs.getColor(context, ColorPrefs.LABEL_USER));
    }

    @Test
    public void importedAppearanceKeysTakePrecedenceOverLegacySettings() {
        Context context = RuntimeEnvironment.getApplication();
        AppPref.set(AppPref.PrefKey.PREF_APP_THEME_INT, AppCompatDelegate.MODE_NIGHT_YES);
        AppPref.set(AppPref.PrefKey.PREF_APP_THEME_CUSTOM_INT, 0);
        SharedPreferences store = context.getSharedPreferences(MaterialAppearance.PREF_FILE, Context.MODE_PRIVATE);
        // SettingsBackupManager carries this entire classified store in appearance-only exports.
        // A restored store is read after restart; migration must never overwrite its explicit keys.
        assertTrue(store.edit().putBoolean(MaterialAppearance.ORIGINAL, true)
                .putInt(MaterialAppearance.NIGHT, AppCompatDelegate.MODE_NIGHT_NO)
                .putBoolean(MaterialAppearance.BLACK, true).commit());
        MaterialAppearance.migrate(context);
        assertTrue(MaterialAppearance.prefersOriginal(context));
        assertEquals(AppCompatDelegate.MODE_NIGHT_NO, MaterialAppearance.requestedNightMode(context));
        assertTrue(MaterialAppearance.prefersBlack(context));
        assertEquals(AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM, MaterialAppearance.normalizeNightMode(999));
    }
}

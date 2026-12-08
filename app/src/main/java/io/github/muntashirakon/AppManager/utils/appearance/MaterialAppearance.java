// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.utils.appearance;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.os.Build;
import android.os.PowerManager;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatDelegate;

import io.github.muntashirakon.AppManager.R;
import io.github.muntashirakon.AppManager.settings.Prefs;
import io.github.muntashirakon.AppManager.utils.AppPref;

/** Process-wide appearance policy, separate from the independent layout/dialog switches. */
public final class MaterialAppearance {
    // This store already travels in appearance-only exports. Old archives simply lack these keys.
    public static final String PREF_FILE = "shiroikuma_main_layout";
    public static final String ORIGINAL = "appmanagerx_original_skin";
    public static final String NIGHT = "appmanagerx_night_mode";
    public static final String BLACK = "appmanagerx_pure_black";
    private static volatile boolean sLoaderUnavailable;

    private MaterialAppearance() {}

    private static SharedPreferences prefs(@NonNull Context context) {
        Context app = context.getApplicationContext();
        return (app != null ? app : context).getSharedPreferences(PREF_FILE, Context.MODE_PRIVATE);
    }

    public static boolean isSupported() {
        // Generated XML role resources use the public ResourcesLoader API. Earlier Android
        // versions retain the complete legacy skin and the M01-M04 independent Material surfaces.
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.R && !sLoaderUnavailable;
    }

    public static void markLoaderUnavailable() {
        sLoaderUnavailable = true;
    }

    public static boolean prefersOriginal(@NonNull Context context) {
        try {
            return prefs(context).getBoolean(ORIGINAL, false);
        } catch (ClassCastException e) {
            return false;
        }
    }

    public static boolean useOriginal(@NonNull Context context) {
        return !isSupported() || prefersOriginal(context);
    }

    public static void setOriginal(@NonNull Context context, boolean original) {
        prefs(context).edit().putBoolean(ORIGINAL, original).apply();
    }

    public static int normalizeNightMode(int mode) {
        switch (mode) {
            case AppCompatDelegate.MODE_NIGHT_NO:
            case AppCompatDelegate.MODE_NIGHT_YES:
            case AppCompatDelegate.MODE_NIGHT_AUTO_BATTERY:
            case AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM:
                return mode;
            default:
                return AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM;
        }
    }

    private static int legacyNightMode() {
        try {
            return normalizeNightMode(AppPref.getInt(AppPref.PrefKey.PREF_APP_THEME_INT));
        } catch (ClassCastException e) {
            return AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM;
        }
    }

    private static boolean legacyBlack() {
        try {
            return AppPref.getInt(AppPref.PrefKey.PREF_APP_THEME_CUSTOM_INT) == 1;
        } catch (ClassCastException e) {
            return false;
        }
    }

    public static int requestedNightMode(@NonNull Context context) {
        SharedPreferences store = prefs(context);
        try {
            return store.contains(NIGHT) ? normalizeNightMode(store.getInt(NIGHT, AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM)) : legacyNightMode();
        } catch (ClassCastException e) {
            return legacyNightMode();
        }
    }

    public static boolean prefersBlack(@NonNull Context context) {
        SharedPreferences store = prefs(context);
        try {
            return store.contains(BLACK) ? store.getBoolean(BLACK, false) : legacyBlack();
        } catch (ClassCastException e) {
            return legacyBlack();
        }
    }

    /** Migrate missing settings only; never erase or reinterpret existing custom colors/layouts. */
    public static void migrate(@NonNull Context context) {
        SharedPreferences store = prefs(context);
        SharedPreferences.Editor editor = store.edit();
        if (!store.contains(ORIGINAL)) editor.putBoolean(ORIGINAL, false);
        if (!store.contains(NIGHT)) editor.putInt(NIGHT, legacyNightMode());
        if (!store.contains(BLACK)) editor.putBoolean(BLACK, legacyBlack());
        editor.apply();
    }

    public static void setNightMode(@NonNull Context context, int mode) {
        int selected = normalizeNightMode(mode);
        prefs(context).edit().putInt(NIGHT, selected).apply();
        AppPref.set(AppPref.PrefKey.PREF_APP_THEME_INT, selected);
    }

    public static void setBlack(@NonNull Context context, boolean black) {
        prefs(context).edit().putBoolean(BLACK, black).apply();
        AppPref.set(AppPref.PrefKey.PREF_APP_THEME_CUSTOM_INT, black ? 1 : 0);
    }

    public static int effectiveNightMode(@NonNull Context context) {
        return useOriginal(context) ? AppCompatDelegate.MODE_NIGHT_YES : requestedNightMode(context);
    }

    public static boolean isDark(@NonNull Context context) {
        switch (effectiveNightMode(context)) {
            case AppCompatDelegate.MODE_NIGHT_YES: return true;
            case AppCompatDelegate.MODE_NIGHT_NO: return false;
            case AppCompatDelegate.MODE_NIGHT_AUTO_BATTERY:
                PowerManager pm = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
                return pm != null && pm.isPowerSaveMode();
            default:
                return (Resources.getSystem().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                        == Configuration.UI_MODE_NIGHT_YES;
        }
    }

    @Nullable
    public static MaterialPalette palette(@NonNull Context context) {
        if (useOriginal(context)) return null;
        return MaterialPalette.forMode(isDark(context), prefersBlack(context));
    }

    /** Exact theme selection for regular, transparent and floating app windows. */
    public static int theme(@NonNull Context context, boolean transparent, boolean floating) {
        MaterialPalette palette = palette(context);
        if (palette == null) return floating ? R.style.AppTheme_YellowOnBlack_Floating
                : transparent ? R.style.AppTheme_YellowOnBlack_Transparent : R.style.AppTheme_YellowOnBlack;
        if (palette == MaterialPalette.LIGHT) return floating ? R.style.AppTheme_AmxMaterial_Light_Floating
                : transparent ? R.style.AppTheme_AmxMaterial_Light_Transparent : R.style.AppTheme_AmxMaterial_Light;
        if (palette == MaterialPalette.BLACK) return floating ? R.style.AppTheme_AmxMaterial_Black_Floating
                : transparent ? R.style.AppTheme_AmxMaterial_Black_Transparent : R.style.AppTheme_AmxMaterial_Black;
        return floating ? R.style.AppTheme_AmxMaterial_Dark_Floating
                : transparent ? R.style.AppTheme_AmxMaterial_Dark_Transparent : R.style.AppTheme_AmxMaterial_Dark;
    }

    public static int splashTheme(@NonNull Context context) {
        MaterialPalette palette = palette(context);
        if (palette == null) return Prefs.Appearance.isPureBlackTheme() ? R.style.AppTheme_Splash_Black : R.style.AppTheme_Splash;
        if (palette == MaterialPalette.LIGHT) return R.style.AppTheme_AmxSplash_Light;
        if (palette == MaterialPalette.BLACK) return R.style.AppTheme_AmxSplash_Black;
        return R.style.AppTheme_AmxSplash_Dark;
    }
}

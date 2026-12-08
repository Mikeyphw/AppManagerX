// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.dialog;

import android.content.Context;
import android.content.res.Configuration;
import android.util.TypedValue;

import androidx.annotation.NonNull;
import androidx.appcompat.view.ContextThemeWrapper;
import androidx.core.graphics.ColorUtils;

import com.google.android.material.color.MaterialColors;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;

import io.github.muntashirakon.ui.R;

/** Appearance-only policy. A host opts in via theme attributes; no operation callbacks are owned here. */
public final class DialogAppearance {
    private static final String PREFS = "shiroikuma_main_layout";
    private static final String KEY = "appmanagerx_material_dialogs_menus";

    private DialogAppearance() {}

    private static int style(@NonNull Context context, int attr) {
        TypedValue value = new TypedValue();
        return context.getTheme().resolveAttribute(attr, value, true) ? value.resourceId : 0;
    }

    public static boolean isEnabled(@NonNull Context context) {
        return style(context, R.attr.amxDialogLightTheme) != 0
                && style(context, R.attr.amxDialogDarkTheme) != 0
                && context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(KEY, true);
    }

    public static void setEnabled(@NonNull Context context, boolean enabled) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(KEY, enabled).apply();
    }

    public static boolean isLight(@NonNull Context context) {
        boolean night = (context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                == Configuration.UI_MODE_NIGHT_YES;
        int ground = MaterialColors.getColor(context, android.R.attr.colorBackground,
                night ? 0xFF202428 : 0xFFF8FAFC);
        return ColorUtils.calculateLuminance(ground) > 0.5;
    }

    /** The marker is applied only to dialog/menu contexts, never to the activity theme. */
    public static boolean isMaterialSurface(@NonNull Context context) {
        TypedValue value = new TypedValue();
        return context.getTheme().resolveAttribute(R.attr.amxMaterialSurface, value, true)
                && value.type == TypedValue.TYPE_INT_BOOLEAN && value.data != 0;
    }

    @NonNull
    public static Context dialogContext(@NonNull Context context) {
        if (!isEnabled(context) || isMaterialSurface(context)) return context;
        int theme = style(context, isLight(context) ? R.attr.amxDialogLightTheme : R.attr.amxDialogDarkTheme);
        return new ContextThemeWrapper(context, theme);
    }

    @NonNull
    public static MaterialAlertDialogBuilder builder(@NonNull Context context) {
        return new MaterialAlertDialogBuilder(dialogContext(context));
    }
}

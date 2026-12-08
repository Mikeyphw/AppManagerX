// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.utils.appearance;

/** Immutable tonal roles shared by XML, programmatic surfaces and the legacy role adapter. */
public final class MaterialPalette {
    public static final MaterialPalette LIGHT = new MaterialPalette(false, false);
    public static final MaterialPalette DARK = new MaterialPalette(true, false);
    public static final MaterialPalette BLACK = new MaterialPalette(true, true);

    public final int surface, container, text, secondary, primary, onPrimary, selected, outline;
    public final int error, onError, errorContainer, onErrorContainer, green, blue, purple, rose;
    public final int frozen, absent, suspended, freeze2, freeze3, freeze4, inverse, onInverse;
    public final boolean dark;

    private MaterialPalette(boolean dark, boolean black) {
        this.dark = dark;
        surface = dark ? (black ? 0xFF000000 : 0xFF202428) : 0xFFF8FAFC;
        container = dark ? 0xFF2C3237 : 0xFFEFF3F6;
        text = dark ? 0xFFE8EEF2 : 0xFF202428;
        secondary = dark ? 0xFFBDC9D0 : 0xFF48545C;
        primary = dark ? 0xFFA1D6DA : 0xFF005C62;
        onPrimary = dark ? 0xFF00363A : 0xFFFFFFFF;
        selected = dark ? 0xFF31454A : 0xFFD6EDEF;
        outline = dark ? 0xFF89969E : 0xFF65747D;
        error = dark ? 0xFFFFC08C : 0xFF8B4010;
        onError = dark ? 0xFF502500 : 0xFFFFFFFF;
        errorContainer = dark ? 0xFF633514 : 0xFFFFDCC4;
        onErrorContainer = dark ? 0xFFFFDCC4 : 0xFF582900;
        green = dark ? 0xFF96D6AB : 0xFF24643C;
        blue = dark ? 0xFFA8D8F5 : 0xFF225F90;
        purple = dark ? 0xFFD7B9FF : 0xFF684397;
        rose = dark ? 0xFFFFB1CE : 0xFF922F59;
        frozen = dark ? 0xFF263A46 : 0xFFE4EFF4;
        absent = dark ? 0xFF392E3D : 0xFFF1E9F2;
        suspended = dark ? 0xFF3A304D : 0xFFEFE7F8;
        freeze2 = dark ? 0xFF233950 : 0xFFE2EBFA;
        freeze3 = dark ? 0xFF352F50 : 0xFFECE8F9;
        freeze4 = dark ? 0xFF4A2D49 : 0xFFF6E4F3;
        inverse = dark ? 0xFFE8EEF2 : 0xFF30373C;
        onInverse = dark ? 0xFF202428 : 0xFFF8FAFC;
    }

    public static MaterialPalette forMode(boolean dark, boolean black) {
        return dark ? (black ? BLACK : DARK) : LIGHT;
    }

    /** Actual roles, not user preference values; unknown text roles have a readable default. */
    public int role(String key) {
        switch (key) {
            case "base_ground": case "topbar_bg": case "dialog_bg": case "menu_bg":
            case "sheet_bg": case "tooltip_bg": return surface;
            case "bar_track": return container;
            case "selection_fill": return selected;
            case "settings_description": case "monitor_detail_id": case "monitor_detail_row_label":
            case "oplog_stage": case "oplog_time": case "oplog_detail": case "oplog_skip":
            case "label_frozen_user": case "monitor_protected": case "version_normal":
            case "apptype_normal": case "date_normal": case "uid_normal": case "sdk_normal":
            case "signature": case "detail_label": case "detail_package": case "detail_version":
            case "oplog_item": return secondary;
            case "ui_divider": case "menu_divider": case "switch_off": case "oplog_guide":
            case "separator_h": case "separator_v": case "monitor_separator_h":
            case "monitor_separator_v": case "dialog_frame": case "menu_frame":
            case "sheet_frame": case "tooltip_frame": return outline;
            case "button_frame": case "button_text": case "switch_on": case "ui_heading":
            case "icon_view": case "section_base": case "selected_frame": case "stroke_user":
            case "chip": case "addpill": case "freeze_thawed": case "freeze_level_1":
            case "monitor_killable": case "monitor_detail_section": case "oplog_batch":
            case "oplog_app": return primary;
            case "role_delete": case "section_warning": case "oplog_fail_mark":
            case "label_system": case "package_trackers": case "date_readable": case "uid_shared":
            case "sdk_cleartext": case "stroke_system": case "monitor_leak": case "oplog_warn":
            case "label_frozen_system": return error;
            case "icon_share": case "section_reach": return error;
            case "icon_connect": case "section_controls": case "version_inactive": case "oplog_ok": return green;
            case "icon_message": case "icon_contact": case "section_words": case "section_frame":
            case "label_frozen": case "freeze_frozen": case "freeze_level_2": case "monitor_user_protected": return blue;
            case "freeze_suspended": case "freeze_level_3": case "apptype_persistent": return purple;
            case "icon_block": case "section_flash": case "freeze_level_4": return rose;
            case "film_frozen": return frozen;
            case "film_uninstalled": return absent;
            case "film_suspended": return suspended;
            case "film_level_2": return freeze2;
            case "film_level_3": return freeze3;
            case "film_level_4": return freeze4;
            // Failure lines retain an explicit high-contrast foreground/background pair.
            case "oplog_fail_bg": return errorContainer;
            case "oplog_fail": return onErrorContainer;
            default: return text;
        }
    }

    /** Generated style roles preserve semantic foreground/background pairings in Material mode. */
    public Integer attribute(String name) {
        if (name == null) return null;
        switch (name) {
            case "colorPrimary": case "colorSecondary": case "colorTertiary":
            case "colorPrimaryFixed": case "colorPrimaryFixedDim": case "colorSecondaryFixed":
            case "colorSecondaryFixedDim": case "colorTertiaryFixed": case "colorTertiaryFixedDim":
            case "colorAccent": case "colorControlActivated": case "android:colorControlActivated":
            case "android:textColorLink": return primary;
            case "colorOnPrimary": case "colorOnSecondary": case "colorOnTertiary":
            case "colorOnPrimaryFixed": case "colorOnPrimaryFixedVariant": case "colorOnSecondaryFixed":
            case "colorOnSecondaryFixedVariant": case "colorOnTertiaryFixed":
            case "colorOnTertiaryFixedVariant": return onPrimary;
            case "colorPrimaryContainer": case "colorSecondaryContainer": case "colorTertiaryContainer":
            case "colorSurfaceVariant": case "android:textColorHighlight": return selected;
            case "colorOnPrimaryContainer": case "colorOnSecondaryContainer": case "colorOnTertiaryContainer":
            case "colorOnSurface": case "colorOnBackground": case "android:textColorPrimary":
            case "android:textColor": case "actionMenuTextColor": case "itemTextColor": return text;
            case "colorOnSurfaceVariant": case "colorControlNormal": case "android:textColorSecondary":
            case "android:textColorTertiary": case "android:textColorHint": case "itemIconTint": return secondary;
            case "colorSurfaceContainer": case "colorSurfaceContainerLow": case "colorSurfaceContainerHigh":
            case "colorSurfaceContainerHighest": return container;
            case "colorSurface": case "colorSurfaceBright": case "colorSurfaceDim":
            case "colorSurfaceContainerLowest": case "android:colorBackground": case "android:windowBackground":
            case "elevationOverlayColor": return surface;
            case "colorOutline": case "colorOutlineVariant": case "strokeColor": return outline;
            case "colorSurfaceInverse": return inverse;
            case "colorOnSurfaceInverse": return onInverse;
            case "colorPrimaryInverse": return dark ? LIGHT.primary : DARK.primary;
            case "colorError": return error;
            case "colorOnError": return onError;
            case "colorErrorContainer": return errorContainer;
            case "colorOnErrorContainer": return onErrorContainer;
            default: return null;
        }
    }
}

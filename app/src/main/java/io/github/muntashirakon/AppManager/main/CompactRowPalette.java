// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

/** Row-local Material tonal roles. The original skin keeps all its existing palette preferences. */
final class CompactRowPalette {
    final int surface, text, secondary, accent, warning, dormant, absent, selected;

    CompactRowPalette(boolean light) {
        surface = light ? 0xFFF8FAFC : 0xFF202428;
        text = light ? 0xFF202428 : 0xFFE8EEF2;
        secondary = light ? 0xFF48545C : 0xFFBDC9D0;
        accent = light ? 0xFF005C62 : 0xFFA1D6DA;
        warning = light ? 0xFF8B4010 : 0xFFFFC08C;
        dormant = light ? 0xFFE4EFF4 : 0xFF263A46;
        absent = light ? 0xFFF1E9F2 : 0xFF392E3D;
        selected = light ? 0xFFD6EDEF : 0xFF31454A;
    }

    int background(boolean installed, boolean frozen, boolean checked) {
        if (checked) return selected;
        if (!installed) return absent;
        return frozen ? dormant : surface;
    }
}

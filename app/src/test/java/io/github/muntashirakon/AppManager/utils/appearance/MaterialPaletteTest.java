// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.utils.appearance;

import org.junit.Test;

import static org.junit.Assert.*;

/** Pure JVM controls: no Android or network dependency. */
public class MaterialPaletteTest {
    private static double luminance(int color) {
        double r = channel((color >> 16) & 255), g = channel((color >> 8) & 255), b = channel(color & 255);
        return .2126 * r + .7152 * g + .0722 * b;
    }

    private static double channel(int c) {
        double v = c / 255.0;
        return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4);
    }

    private static void readable(int fg, int bg) {
        double a = luminance(fg), b = luminance(bg);
        double ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
        assertTrue(String.format("%08x on %08x: %.2f", fg, bg, ratio), ratio >= 4.5);
    }

    @Test
    public void semanticColorsRemainReadableOnNormalAndDormantSurfaces() {
        for (MaterialPalette p : new MaterialPalette[]{MaterialPalette.LIGHT, MaterialPalette.DARK, MaterialPalette.BLACK}) {
            for (int bg : new int[]{p.surface, p.container, p.selected, p.frozen, p.absent,
                    p.suspended, p.freeze2, p.freeze3, p.freeze4}) {
                readable(p.text, bg);
                readable(p.secondary, bg);
            }
            for (int fg : new int[]{p.primary, p.error, p.green, p.blue, p.purple, p.rose}) {
                readable(fg, p.surface);
                readable(fg, p.container);
            }
            readable(p.onPrimary, p.primary);
            readable(p.onError, p.error);
            readable(p.onErrorContainer, p.errorContainer);
            readable(p.onInverse, p.inverse);
            readable(p.role("oplog_fail_mark"), p.role("oplog_fail_bg"));
            readable(p.role("freeze_level_2"), p.role("film_level_2"));
            readable(p.role("freeze_level_3"), p.role("film_level_3"));
            readable(p.role("freeze_level_4"), p.role("film_level_4"));
        }
    }

    @Test
    public void pureBlackDoesNotOverrideLightAndSemanticPairsAreStable() {
        assertSame(MaterialPalette.LIGHT, MaterialPalette.forMode(false, true));
        assertSame(MaterialPalette.DARK, MaterialPalette.forMode(true, false));
        assertSame(MaterialPalette.BLACK, MaterialPalette.forMode(true, true));
        assertEquals(0xff000000, MaterialPalette.BLACK.surface);
        for (MaterialPalette p : new MaterialPalette[]{MaterialPalette.LIGHT, MaterialPalette.DARK, MaterialPalette.BLACK}) {
            assertEquals(p.surface, p.role("base_ground"));
            assertEquals(p.text, p.role("base_text"));
            assertEquals(p.onPrimary, p.attribute("colorOnPrimary").intValue());
            assertEquals(p.errorContainer, p.attribute("colorErrorContainer").intValue());
            assertNull(p.attribute("unknownAttribute"));
        }
    }
}

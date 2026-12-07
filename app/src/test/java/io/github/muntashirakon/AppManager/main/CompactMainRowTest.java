// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

import static org.junit.Assert.*;

import android.content.Context;
import android.view.ContextThemeWrapper;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.core.graphics.ColorUtils;

import com.google.android.material.card.MaterialCardView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;

import io.github.muntashirakon.AppManager.R;

@RunWith(RobolectricTestRunner.class)
public class CompactMainRowTest {
    private Context context() {
        return new ContextThemeWrapper(RuntimeEnvironment.getApplication(), R.style.AppTheme_YellowOnBlack);
    }

    @Test
    public void bothLayoutsProvideSameOperationsAndPane() {
        Context context = context();
        LayoutInflater inflater = LayoutInflater.from(context);
        FrameLayout parent = new FrameLayout(context);
        MainRecyclerAdapter.ViewHolder old = new MainRecyclerAdapter.ViewHolder(
                inflater.inflate(R.layout.item_main, parent, false));
        MainRecyclerAdapter.ViewHolder compact = new MainRecyclerAdapter.ViewHolder(
                inflater.inflate(R.layout.item_main_compact, parent, false));
        assertFalse(old.compact);
        assertTrue(compact.compact);
        int[] required = {R.id.icon, R.id.freeze_indicator, R.id.freeze_level_badge, R.id.kill_badge,
                R.id.exempt_icon, R.id.note_pill, R.id.profile_add_pill, R.id.profile_pills,
                R.id.label, R.id.packageName, R.id.shareid, R.id.date, R.id.version, R.id.isSystem,
                R.id.size, R.id.sha, R.id.backup_version, R.id.backup_date, R.id.backup_time, R.id.app_pane};
        for (int id : required) {
            assertNotNull(old.itemView.findViewById(id));
            assertNotNull(compact.itemView.findViewById(id));
        }
        assertTrue(((MaterialCardView) compact.itemView).isCheckable());
        assertEquals(View.GONE, compact.rightColumn.getVisibility());
        assertEquals(View.GONE, compact.compactActionStrip.getVisibility());
        assertEquals(View.GONE, compact.appPane.getVisibility());
        int minTarget = Math.round(48 * context.getResources().getDisplayMetrics().density);
        assertTrue(compact.compactDetailsAction.getLayoutParams().width >= minTarget);
        assertTrue(compact.compactDetailsAction.getLayoutParams().height >= minTarget);
        assertTrue(compact.compactFreezeAction.getMinimumWidth() >= minTarget);
    }

    @Test
    public void collapsedTitleHasSpaceOnNarrowAndWideRows() {
        Context context = context();
        View card = LayoutInflater.from(context).inflate(R.layout.item_main_compact, new FrameLayout(context), false);
        TextView label = card.findViewById(R.id.label);
        label.setText("A long application name for narrow screens and large text");
        ((TextView) card.findViewById(R.id.packageName)).setText("com.example.long.application.package");
        ((TextView) card.findViewById(R.id.compact_summary)).setText("User · Active · Backup");
        float density = context.getResources().getDisplayMetrics().density;
        for (int dp : new int[]{220, 320, 480, 720}) {
            int width = Math.round(dp * density);
            card.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
            card.layout(0, 0, width, card.getMeasuredHeight());
            assertTrue("label collapsed at " + dp, label.getMeasuredWidth() > 0);
            assertTrue(card.findViewById(R.id.compact_details_action).getMeasuredWidth() >= Math.round(48 * density));
        }
    }

    @Test
    public void compactPreferenceIsReversibleWithoutResettingGrid() {
        Context context = context();
        boolean previous = MainLayoutPrefs.useCompactRows(context);
        int columns = MainLayoutPrefs.getColumns(context);
        try {
            MainLayoutPrefs.setCompactRows(context, false);
            assertFalse(MainLayoutPrefs.useCompactRows(context));
            MainLayoutPrefs.setCompactRows(context, true);
            assertTrue(MainLayoutPrefs.useCompactRows(context));
            assertEquals(columns, MainLayoutPrefs.getColumns(context));
        } finally {
            MainLayoutPrefs.setCompactRows(context, previous);
        }
    }

    @Test
    public void rowPaletteIsReadableAndStatePrecedenceIsStable() {
        for (boolean light : new boolean[]{false, true}) {
            CompactRowPalette p = new CompactRowPalette(light);
            for (int background : new int[]{p.surface, p.dormant, p.absent, p.selected}) {
                for (int text : new int[]{p.text, p.secondary, p.accent, p.warning}) {
                    assertTrue(ColorUtils.calculateContrast(text, background) >= 4.5);
                }
            }
            assertEquals(p.selected, p.background(false, true, true));
            assertEquals(p.absent, p.background(false, true, false));
            assertEquals(p.dormant, p.background(true, true, false));
            assertEquals(p.surface, p.background(true, false, false));
        }
    }
}

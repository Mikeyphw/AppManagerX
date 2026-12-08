// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

import static org.junit.Assert.*;

import android.content.Context;
import android.view.ContextThemeWrapper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.appcompat.widget.LinearLayoutCompat;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import io.github.muntashirakon.AppManager.R;
import io.github.muntashirakon.AppManager.db.entity.Backup;
import io.github.muntashirakon.AppManager.utils.AppNotesManager;
import io.github.muntashirakon.widget.FlowLayout;

@RunWith(RobolectricTestRunner.class)
public class ExpandedAppPaneTest {
    private static Context context() {
        return new ContextThemeWrapper(RuntimeEnvironment.getApplication(), R.style.AppTheme_YellowOnBlack);
    }

    private static ApplicationItem item(String name, boolean installed) {
        ApplicationItem item = new ApplicationItem();
        item.packageName = name;
        item.label = name;
        item.versionName = "1.2.3-long-version";
        item.isInstalled = installed;
        item.isUser = true;
        item.hasActivities = installed;
        item.freezeLevel = installed ? 2 : 0;
        return item;
    }

    private static void configure(Context context, List<String> visible) {
        List<String> hidden = new ArrayList<>(AppPanePrefs.ALL_KEYS);
        hidden.removeAll(visible);
        AppPanePrefs.save(context, visible, hidden);
    }

    private static final class Host implements AppPaneBinder.Host {
        final List<String> calls = new ArrayList<>();
        @Override public void onPaneAction(String key, ApplicationItem item) {
            calls.add(key + ":" + item.packageName);
        }
        @Override public void onPaneReordered() { }
    }

    private static FlowLayout actions(LinearLayoutCompat pane, boolean material) {
        ViewGroup content = material ? (ViewGroup) pane.getChildAt(0) : pane;
        return (FlowLayout) content.getChildAt(content.getChildCount() - 1);
    }

    private static boolean containsText(View view, String value) {
        if (view instanceof TextView) return value.contentEquals(((TextView) view).getText());
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                if (containsText(group.getChildAt(i), value)) return true;
            }
        }
        return false;
    }

    @Test
    public void bothSkinsPreserveConfiguredActionOrderAndEligibility() {
        Context context = context();
        List<String> order = Arrays.asList("open", "freeze_level_2", "restore", "backup", "note", "clear_data");
        configure(context, order);
        ApplicationItem app = item("com.example.installed", true);
        LinearLayoutCompat pane = new LinearLayoutCompat(context);
        for (boolean material : new boolean[]{true, false}) {
            Host host = new Host();
            AppPaneBinder.bind(pane, app, host, material, true, Collections.emptyList());
            FlowLayout actions = actions(pane, material);
            assertEquals(5, actions.getChildCount());
            for (int i = 0; i < actions.getChildCount(); i++) actions.getChildAt(i).performClick();
            assertEquals(Arrays.asList("open:com.example.installed", "freeze_level_2:com.example.installed",
                    "backup:com.example.installed", "note:com.example.installed", "clear_data:com.example.installed"), host.calls);
            if (material) {
                assertTrue(actions.getChildAt(1).isSelected());
                assertFalse(actions.getChildAt(0).isSelected());
                assertNotNull(androidx.core.view.ViewCompat.getStateDescription(actions.getChildAt(1)));
            }
        }
        assertEquals(order, AppPanePrefs.loadVisibleOrder(context));
    }

    @Test
    public void recycledPaneDropsOldActionsAndAnnotations() {
        Context context = context();
        configure(context, Arrays.asList("open", "backup", "restore", "share_backup", "note"));
        ApplicationItem first = item("com.example.first", true);
        ApplicationItem second = item("com.example.second", false);
        second.backup = new Backup();
        second.backup.versionName = "backup-version";
        AppNotesManager.setNote(context, first.packageName, "first note\nsecond line");
        try {
            LinearLayoutCompat pane = new LinearLayoutCompat(context);
            Host host = new Host();
            AppPaneBinder.bind(pane, first, host, true, true, Collections.singletonList("Important profile"));
            assertTrue(containsText(pane, "first note\nsecond line"));
            assertTrue(containsText(pane, "Important profile"));
            View oldAction = actions(pane, true).getChildAt(0);
            AppPaneBinder.bind(pane, second, host, true, true, Collections.emptyList());
            assertFalse(containsText(pane, "first note\nsecond line"));
            assertFalse(containsText(pane, "Important profile"));
            assertTrue(containsText(pane, "backup-version"));
            oldAction.performClick();
            assertTrue(host.calls.isEmpty());
            FlowLayout actions = actions(pane, true);
            assertEquals(3, actions.getChildCount());
            for (int i = 0; i < actions.getChildCount(); i++) actions.getChildAt(i).performClick();
            assertEquals(Arrays.asList("restore:com.example.second", "share_backup:com.example.second",
                    "note:com.example.second"), host.calls);
        } finally {
            AppNotesManager.clear(context, first.packageName);
        }
    }

    @Test
    public void materialActionsWrapAndKeepTouchTargetsInLtrAndRtl() {
        Context context = context();
        configure(context, Arrays.asList("open", "app_info", "freeze_level_2", "backup", "clear_data", "note"));
        ApplicationItem app = item("com.example.width", true);
        LinearLayoutCompat pane = new LinearLayoutCompat(context);
        pane.setOrientation(LinearLayoutCompat.VERTICAL);
        float density = context.getResources().getDisplayMetrics().density;
        int target = Math.round(48 * density);
        for (int direction : new int[]{View.LAYOUT_DIRECTION_LTR, View.LAYOUT_DIRECTION_RTL}) {
            pane.setLayoutDirection(direction);
            AppPaneBinder.bind(pane, app, new Host(), true, true, Collections.emptyList());
            FlowLayout flow = actions(pane, true);
            for (int dp : new int[]{220, 320, 600, 840}) {
                int width = Math.round(dp * density);
                pane.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
                pane.layout(0, 0, width, pane.getMeasuredHeight());
                for (int i = 0; i < flow.getChildCount(); i++) {
                    TextView action = (TextView) flow.getChildAt(i);
                    assertTrue(action.getMeasuredHeight() >= target);
                    assertTrue(action.getMeasuredWidth() >= target);
                    assertTrue(action.getLeft() >= 0);
                    assertTrue(action.getRight() <= flow.getWidth());
                    assertNull(action.getEllipsize());
                }
            }
        }
    }

    @Test
    public void reorderKeepsUnavailableAndHiddenActionsAndRejectsStaleOrder() {
        List<String> configured = Arrays.asList("open", "restore", "backup", "note");
        List<String> placed = Arrays.asList("open", "backup", "note");
        assertEquals(Arrays.asList("note", "restore", "open", "backup"),
                AppPanePolicy.mergeOrder(configured, placed, Arrays.asList("note", "open", "backup")));
        assertEquals(configured, AppPanePolicy.mergeOrder(configured, placed, Arrays.asList("note", "note", "backup")));
        List<String> changed = Arrays.asList("backup", "restore", "open", "note");
        assertEquals(changed, AppPanePolicy.mergeOrder(changed, placed, Arrays.asList("note", "open", "backup")));
    }

    @Test
    public void panePreferenceIsIndependentAndReversible() {
        Context context = context();
        boolean old = MainLayoutPrefs.useMaterialPane(context);
        boolean rows = MainLayoutPrefs.useCompactRows(context);
        boolean toolbar = MainLayoutPrefs.useCompactToolbar(context);
        List<String> visible = AppPanePrefs.loadVisibleOrder(context);
        List<String> hidden = AppPanePrefs.loadHiddenOrder(context);
        try {
            MainLayoutPrefs.setMaterialPane(context, false);
            assertFalse(MainLayoutPrefs.useMaterialPane(context));
            MainLayoutPrefs.setMaterialPane(context, true);
            assertTrue(MainLayoutPrefs.useMaterialPane(context));
            assertEquals(rows, MainLayoutPrefs.useCompactRows(context));
            assertEquals(toolbar, MainLayoutPrefs.useCompactToolbar(context));
            assertEquals(visible, AppPanePrefs.loadVisibleOrder(context));
            assertEquals(hidden, AppPanePrefs.loadHiddenOrder(context));
        } finally {
            MainLayoutPrefs.setMaterialPane(context, old);
        }
    }
}

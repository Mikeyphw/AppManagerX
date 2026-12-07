// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

import static org.junit.Assert.*;

import android.annotation.SuppressLint;
import android.content.Context;
import android.os.Looper;
import android.view.ContextThemeWrapper;
import android.view.LayoutInflater;
import android.view.Menu;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.appcompat.view.menu.MenuItemImpl;
import androidx.appcompat.widget.Toolbar;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.LooperMode;

import java.time.Duration;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import io.github.muntashirakon.AppManager.R;
import io.github.muntashirakon.AppManager.misc.AdvancedSearchView;
import io.github.muntashirakon.AppManager.misc.SearchViewDebouncer;

@RunWith(RobolectricTestRunner.class)
@LooperMode(LooperMode.Mode.PAUSED)
public class MainToolbarSkinTest {
    private Context context() {
        return new ContextThemeWrapper(RuntimeEnvironment.getApplication(), R.style.AppTheme_YellowOnBlack);
    }

    private static final class Fixture {
        final FrameLayout host;
        final AdvancedSearchView search;
        final MainToolbarSkin skin;

        Fixture(Context context) {
            host = (FrameLayout) LayoutInflater.from(context).inflate(R.layout.view_main_top_toolbar,
                    new FrameLayout(context), false);
            Toolbar toolbar = host.findViewById(R.id.toolbar);
            search = new AdvancedSearchView(context);
            search.setIconifiedByDefault(false);
            toolbar.addView(search, new Toolbar.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT));
            skin = new MainToolbarSkin(host, search);
        }

        Menu menu(int widthDp) {
            skin.toolbar.getMenu().clear();
            skin.toolbar.inflateMenu(R.menu.activity_main_actions);
            Menu menu = skin.toolbar.getMenu();
            skin.configureMenu(menu, MainToolbarPolicy.directActions(widthDp));
            return menu;
        }
    }

    @Test
    @SuppressLint("RestrictedApi")
    public void compactMenuRelocatesWithoutRemovingActions() {
        Fixture f = new Fixture(context());
        f.skin.apply(false);
        Menu legacy = f.menu(320);
        Set<Integer> ids = new HashSet<>();
        Set<Integer> visible = new HashSet<>();
        for (int i = 0; i < legacy.size(); ++i) {
            ids.add(legacy.getItem(i).getItemId());
            if (legacy.getItem(i).isVisible()) visible.add(legacy.getItem(i).getItemId());
        }
        assertNotNull(legacy.findItem(R.id.action_process_monitor).getActionView());
        f.skin.apply(true);
        for (int width : new int[]{220, 320, 360, 480, 600, 840}) {
            Menu menu = f.menu(width);
            Set<Integer> now = new HashSet<>();
            Set<Integer> nowVisible = new HashSet<>();
            int direct = 0;
            for (int i = 0; i < menu.size(); ++i) {
                now.add(menu.getItem(i).getItemId());
                if (menu.getItem(i).isVisible()) nowVisible.add(menu.getItem(i).getItemId());
                if (((MenuItemImpl) menu.getItem(i)).requiresActionButton()) ++direct;
            }
            assertEquals(ids, now);
            assertEquals(visible, nowVisible);
            assertEquals(MainToolbarPolicy.directActions(width), direct);
            assertNull(menu.findItem(R.id.action_process_monitor).getActionView());
            assertFalse(menu.findItem(R.id.action_clean_backups).isVisible());
        }
        f.skin.apply(false);
        assertNotNull(f.menu(320).findItem(R.id.action_process_monitor).getActionView());
    }

    @Test
    public void boundedHostHasSearchSpaceOnNarrowWideAndRtlLayouts() {
        Context context = context();
        Fixture f = new Fixture(context);
        f.skin.apply(true);
        f.search.setQueryAndTypeSilently("com.example", AdvancedSearchView.SEARCH_TYPE_PREFIX);
        float density = context.getResources().getDisplayMetrics().density;
        for (int direction : new int[]{View.LAYOUT_DIRECTION_LTR, View.LAYOUT_DIRECTION_RTL}) {
            f.host.setLayoutDirection(direction);
            for (int dp : new int[]{220, 320, 360, 600, 840}) {
                f.menu(dp);
                int width = Math.round(dp * density);
                f.host.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
                f.host.layout(0, 0, width, f.host.getMeasuredHeight());
                assertSame(f.host, f.skin.toolbar.getParent());
                assertEquals(width, f.skin.toolbar.getMeasuredWidth());
                assertEquals(View.GONE, f.host.findViewById(R.id.toolbar_scroller).getVisibility());
                TextView text = f.search.findViewById(androidx.appcompat.R.id.search_src_text);
                assertTrue("search squeezed at " + dp, text.getMeasuredWidth() > 0);
                View mode = f.search.findViewById(androidx.appcompat.R.id.search_mag_icon);
                View clear = f.search.findViewById(androidx.appcompat.R.id.search_close_btn);
                int target = Math.round(48 * density);
                assertEquals(target, mode.getLayoutParams().width);
                assertEquals(target, clear.getLayoutParams().width);
                assertEquals("com.example", f.search.getQuery().toString());
                assertEquals(AdvancedSearchView.SEARCH_TYPE_PREFIX, f.search.getSearchType());
            }
        }
        f.skin.apply(false);
        assertSame(f.host.findViewById(R.id.toolbar_scroller), f.skin.toolbar.getParent());
        assertEquals("com.example", f.search.getQuery().toString());
        f.skin.apply(true);
        assertSame(f.host, f.skin.toolbar.getParent());
        assertEquals("com.example", f.search.getQuery().toString());
    }

    @Test
    public void preferenceIsIndependentFromRowSkinAndGrid() {
        Context context = context();
        boolean toolbar = MainLayoutPrefs.useCompactToolbar(context);
        boolean row = MainLayoutPrefs.useCompactRows(context);
        int columns = MainLayoutPrefs.getColumns(context);
        try {
            MainLayoutPrefs.setCompactToolbar(context, false);
            assertFalse(MainLayoutPrefs.useCompactToolbar(context));
            MainLayoutPrefs.setCompactToolbar(context, true);
            assertTrue(MainLayoutPrefs.useCompactToolbar(context));
            assertEquals(row, MainLayoutPrefs.useCompactRows(context));
            assertEquals(columns, MainLayoutPrefs.getColumns(context));
        } finally {
            MainLayoutPrefs.setCompactToolbar(context, toolbar);
        }
    }

    @Test
    public void modelSynchronizationCancelsStaleKeyboardDebounceAndPreservesModes() {
        Fixture f = new Fixture(context());
        f.skin.apply(true);
        SearchViewDebouncer debouncer = new SearchViewDebouncer(SearchViewDebouncer.DELAY_STANDARD);
        List<String> calls = new ArrayList<>();
        debouncer.bindAdvanced(f.search, (q, t) -> calls.add(t + ":" + q));
        try {
            f.search.setQuery("stale keyboard input", false);
            debouncer.unbind();
            int[] types = {AdvancedSearchView.SEARCH_TYPE_CONTAINS, AdvancedSearchView.SEARCH_TYPE_PREFIX,
                    AdvancedSearchView.SEARCH_TYPE_SUFFIX, AdvancedSearchView.SEARCH_TYPE_REGEX};
            for (int type : types) {
                f.search.setQueryAndTypeSilently("saved", type);
                assertEquals(type, f.search.getSearchType());
                assertEquals("saved", f.search.getQuery().toString());
                assertNotNull(f.search.findViewById(androidx.appcompat.R.id.search_mag_icon).getContentDescription());
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(500));
                assertTrue(calls.isEmpty());
                f.search.setQuery("new query", true);
                assertEquals(type + ":new query", calls.get(0));
                calls.clear();
            }
            f.search.setQueryAndTypeSilently(null, 0);
            assertEquals("", f.search.getQuery().toString());
            assertEquals(AdvancedSearchView.SEARCH_TYPE_CONTAINS, f.search.getSearchType());
        } finally {
            debouncer.unbind();
        }
    }
}

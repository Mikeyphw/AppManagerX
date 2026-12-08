// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

import android.content.Context;
import android.graphics.PorterDuff;
import android.graphics.drawable.GradientDrawable;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.appcompat.widget.ActionMenuView;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.ColorUtils;

import com.google.android.material.appbar.MaterialToolbar;

import io.github.muntashirakon.AppManager.R;
import io.github.muntashirakon.AppManager.misc.AdvancedSearchView;
import io.github.muntashirakon.AppManager.utils.ForkPalette;

/** Main-screen-only toolbar appearance; preserves the actual search and action-bar instances. */
final class MainToolbarSkin {
    private final FrameLayout host;
    private final HorizontalScrollView scroller;
    final MaterialToolbar toolbar;
    private final AdvancedSearchView search;
    private final ImageView mode;
    private final ImageView close;
    private final TextView text;
    private final ViewGroup.MarginLayoutParams frame;
    private final int modeWidth, modeHeight, closeWidth, closeHeight, textMinWidth;
    private final int frameStart, frameEnd, insetStart, insetEnd;
    private final CharSequence originalHint;
    private final CharSequence originalModeDescription;
    private final int originalHighlight;
    private boolean compact;
    private boolean initialized;
    private CompactRowPalette palette;

    MainToolbarSkin(@NonNull FrameLayout host, @NonNull AdvancedSearchView search) {
        this.host = host;
        this.search = search;
        scroller = host.findViewById(R.id.toolbar_scroller);
        toolbar = host.findViewById(R.id.toolbar);
        mode = search.findViewById(androidx.appcompat.R.id.search_mag_icon);
        close = search.findViewById(androidx.appcompat.R.id.search_close_btn);
        text = search.findViewById(androidx.appcompat.R.id.search_src_text);
        frame = (ViewGroup.MarginLayoutParams) search.findViewById(androidx.appcompat.R.id.search_edit_frame).getLayoutParams();
        modeWidth = mode.getLayoutParams().width;
        modeHeight = mode.getLayoutParams().height;
        closeWidth = close.getLayoutParams().width;
        closeHeight = close.getLayoutParams().height;
        textMinWidth = text.getMinWidth();
        frameStart = frame.getMarginStart();
        frameEnd = frame.getMarginEnd();
        insetStart = toolbar.getContentInsetStart();
        insetEnd = toolbar.getContentInsetEnd();
        originalHint = search.getBaseQueryHint();
        originalModeDescription = mode.getContentDescription();
        originalHighlight = text.getHighlightColor();
    }

    boolean isCompact() {
        return compact;
    }

    int iconColor() {
        return compact ? palette.text : ContextCompat.getColor(host.getContext(), R.color.theme_bright_yellow);
    }

    int activeColor() {
        return compact ? palette.accent : iconColor();
    }

    int clearColor() {
        return compact ? palette.warning : 0xFFFF0028;
    }

    int actionBudget(int widthPx) {
        return MainToolbarPolicy.directActions(Math.round(widthPx / host.getResources().getDisplayMetrics().density));
    }

    /** Only relocate actions; original handlers and visibility conditions remain authoritative. */
    void configureMenu(@NonNull Menu menu, int budget) {
        if (!compact) return;
        menu.findItem(R.id.action_process_monitor).setActionView((View) null);
        for (int i = 0; i < menu.size(); ++i) {
            MenuItem action = menu.getItem(i);
            int actionId = action.getItemId();
            boolean direct = (actionId == R.id.action_list_options && budget >= 1)
                    || (actionId == R.id.action_sort && budget >= 2);
            action.setShowAsAction(direct ? MenuItem.SHOW_AS_ACTION_ALWAYS : MenuItem.SHOW_AS_ACTION_NEVER);
        }
    }

    private int dp(int value) {
        return Math.round(value * host.getResources().getDisplayMetrics().density);
    }

    private static void size(View view, int width, int height) {
        ViewGroup.LayoutParams params = view.getLayoutParams();
        params.width = width;
        params.height = height;
        view.setLayoutParams(params);
    }

    void apply(boolean compact) {
        Context context = host.getContext();
        boolean light = ColorUtils.calculateLuminance(ForkPalette.get(context, ForkPalette.GROUND)) > 0.5;
        palette = new CompactRowPalette(light);
        boolean hadFocus = search.hasFocus();
        if (!initialized || this.compact != compact) {
            initialized = true;
            this.compact = compact;
            toolbar.dismissPopupMenus();
            ViewGroup parent = (ViewGroup) toolbar.getParent();
            if (compact && parent != host) {
                parent.removeView(toolbar);
                scroller.setVisibility(View.GONE);
                host.addView(toolbar, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(56)));
            } else if (!compact && parent != scroller) {
                parent.removeView(toolbar);
                scroller.setVisibility(View.VISIBLE);
                scroller.addView(toolbar, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(40)));
            }
        }
        int theme = compact ? (light ? R.style.ThemeOverlay_AppManager_CompactToolbar_Light
                : R.style.ThemeOverlay_AppManager_CompactToolbar_Dark) : R.style.ThemeOverlay_AppManager_PopupMenu;
        theme = io.github.muntashirakon.AppManager.utils.MenuPills.popupTheme(context, theme);
        toolbar.setPopupTheme(theme);
        for (int i = 0; i < toolbar.getChildCount(); ++i) {
            if (toolbar.getChildAt(i) instanceof ActionMenuView) {
                ((ActionMenuView) toolbar.getChildAt(i)).setPopupTheme(theme);
            }
        }
        toolbar.setContentInsetsRelative(compact ? dp(4) : insetStart, compact ? dp(4) : insetEnd);
        if (compact) {
            toolbar.setBackgroundColor(palette.surface);
            GradientDrawable field = new GradientDrawable();
            field.setColor(palette.dormant);
            field.setCornerRadius(dp(24));
            search.setBackground(field);
            search.setUnconstrainedWidth(0);
            size(mode, dp(48), dp(48));
            size(close, dp(48), dp(48));
            text.setMinWidth(0);
            frame.setMarginStart(0);
            frame.setMarginEnd(0);
            search.setQueryHint(context.getText(R.string.amx_search_apps));
            search.setCompactPopupTheme(theme);
            text.setHighlightColor(palette.selected);
        } else {
            toolbar.setBackgroundColor(android.graphics.Color.TRANSPARENT);
            search.setBackground(ContextCompat.getDrawable(context, R.drawable.main_search_bar_bg));
            search.setUnconstrainedWidth(context.getResources().getDimensionPixelSize(R.dimen.main_search_bar_scroll_width));
            size(mode, modeWidth, modeHeight);
            size(close, closeWidth, closeHeight);
            text.setMinWidth(textMinWidth);
            frame.setMarginStart(frameStart);
            frame.setMarginEnd(frameEnd);
            search.setQueryHint(originalHint);
            search.setCompactPopupTheme(0);
            mode.setContentDescription(originalModeDescription);
            text.setHighlightColor(originalHighlight);
        }
        search.setBackgroundTintList(null);
        search.findViewById(androidx.appcompat.R.id.search_edit_frame).setLayoutParams(frame);
        int muted = compact ? palette.secondary : ContextCompat.getColor(context, R.color.theme_muted_yellow);
        mode.setColorFilter(muted, PorterDuff.Mode.SRC_IN);
        close.setColorFilter(iconColor(), PorterDuff.Mode.SRC_IN);
        text.setHintTextColor(muted);
        text.setTextColor(iconColor());
        search.setSearchTypeButtonTint(iconColor());
        // Moving the toolbar may clear focus, but must not change its query or force a new keyboard.
        if (hadFocus && !search.hasFocus()) search.requestFocus();
        toolbar.requestLayout();
    }
}

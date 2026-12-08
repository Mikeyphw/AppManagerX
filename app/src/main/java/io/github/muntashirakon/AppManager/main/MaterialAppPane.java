// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.appcompat.widget.AppCompatTextView;
import androidx.appcompat.widget.LinearLayoutCompat;
import androidx.core.graphics.ColorUtils;
import androidx.core.view.ViewCompat;

import io.github.muntashirakon.AppManager.utils.ForkPalette;

/** Scoped Material presentation for the unrolled main-list pane, not the shared row or batch UI. */
final class MaterialAppPane {
    final Context context;
    final CompactRowPalette palette;

    MaterialAppPane(@NonNull Context context) {
        this.context = context;
        palette = new CompactRowPalette(ColorUtils.calculateLuminance(
                ForkPalette.get(context, ForkPalette.GROUND)) > 0.5);
    }

    int dp(int value) {
        return Math.round(value * context.getResources().getDisplayMetrics().density);
    }

    private GradientDrawable shape(int fill, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        shape.setCornerRadius(dp(radius));
        return shape;
    }

    LinearLayoutCompat content() {
        LinearLayoutCompat panel = new LinearLayoutCompat(context);
        panel.setOrientation(LinearLayoutCompat.VERTICAL);
        panel.setLayoutParams(new LinearLayoutCompat.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        panel.setBackground(shape(palette.surface, 12));
        panel.setPaddingRelative(dp(12), dp(8), dp(12), dp(12));
        return panel;
    }

    TextView heading(int title) {
        TextView view = text(context.getText(title), 14, palette.text);
        view.setTypeface(Typeface.DEFAULT_BOLD);
        view.setPaddingRelative(0, dp(8), 0, dp(6));
        ViewCompat.setAccessibilityHeading(view, true);
        return view;
    }

    private TextView text(CharSequence text, int size, int ink) {
        TextView view = new AppCompatTextView(context);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(ink);
        view.setSingleLine(false);
        view.setEllipsize(null);
        view.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        return view;
    }

    /** A label and its value wrap independently, preserving long localized values. */
    LinearLayoutCompat fact(int label, CharSequence value) {
        LinearLayoutCompat block = new LinearLayoutCompat(context);
        block.setOrientation(LinearLayoutCompat.VERTICAL);
        block.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        block.setPaddingRelative(dp(8), dp(6), dp(8), dp(6));
        block.setBackground(shape(palette.dormant, 8));
        block.addView(text(context.getText(label), 12, palette.secondary));
        TextView detail = text(value, 14, palette.text);
        detail.setTextIsSelectable(false);
        block.addView(detail);
        return block;
    }

    TextView action(String key, CharSequence title, int iconRes, boolean active) {
        int ink = AppPanePolicy.actionInk(palette, key, active);
        TextView view = text(title, 14, ink);
        view.setTypeface(Typeface.DEFAULT, Typeface.NORMAL);
        view.setMinHeight(dp(48));
        view.setMinWidth(dp(48));
        view.setPaddingRelative(dp(12), dp(8), dp(12), dp(8));
        GradientDrawable background = shape(AppPanePolicy.actionFill(palette, active), 10);
        if (!active) background.setStroke(Math.max(1, dp(1)), ink);
        view.setBackground(new RippleDrawable(ColorStateList.valueOf(
                ColorUtils.setAlphaComponent(ink, 40)), background, null));
        view.setClickable(true);
        view.setFocusable(true);
        view.setSelected(active);
        if (iconRes != 0) RowPills.setActionGlyph(view, iconRes, ink);
        view.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return view;
    }

    TextView emptyActions(int title) {
        return text(context.getText(title), 13, palette.secondary);
    }
}

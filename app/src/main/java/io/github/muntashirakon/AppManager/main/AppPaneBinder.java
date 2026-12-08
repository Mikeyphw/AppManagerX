// SPDX-License-Identifier: GPL-3.0-or-later

package io.github.muntashirakon.AppManager.main;

import android.content.Context;
import android.text.TextUtils;
import android.text.format.Formatter;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.widget.AppCompatTextView;
import androidx.appcompat.widget.LinearLayoutCompat;


import java.text.DateFormat;
import java.util.Date;
import java.util.ArrayList;
import java.util.List;

import io.github.muntashirakon.AppManager.R;
import io.github.muntashirakon.AppManager.fonts.ColorPrefs;
import io.github.muntashirakon.AppManager.utils.ForkThemeUtils;
import io.github.muntashirakon.AppManager.utils.AppNotesManager;
import io.github.muntashirakon.AppManager.utils.ForkPalette;

/**
 * Fork (白い熊, +118): fills the pane that a tap unrolls under a row.
 *
 * <p>It answers the question the old behaviour answered badly. A tap used to leave the list
 * entirely for App details, so learning one fact about one app cost the place you were in; and
 * the actions lived in a bottom bar whose labels were cut off. Here the facts the row cannot fit
 * are stated plainly, and every action is a full-width-legible pill.
 *
 * <p>Everything is rebuilt on each bind rather than kept: a row is recycled, an app's state
 * changes under it, and a pane that remembered anything would be showing another app's facts.
 */
public final class AppPaneBinder {
    /** What the pane needs the list to do for it. Implemented by the adapter. */
    public interface Host {
        void onPaneAction(@NonNull String key, @NonNull ApplicationItem item);

        /** The pills were dragged into a new order and saved; redraw the open pane. */
        void onPaneReordered();
    }

    private AppPaneBinder() {
    }

    /** Rebuild the pane using the existing registry, eligibility rules and host dispatcher. */
    public static void bind(@NonNull LinearLayoutCompat pane, @NonNull ApplicationItem item,
                            @NonNull Host host, boolean material, boolean compactRow,
                            @NonNull List<String> profiles) {
        Context context = pane.getContext();
        pane.removeAllViews();
        // Reset the background on every bind; switching skins must not retain a recycled panel.
        if (compactRow) pane.setBackgroundColor(ForkPalette.get(context, ForkPalette.GROUND));
        else pane.setBackground(null);
        MaterialAppPane style = material ? new MaterialAppPane(context) : null;
        LinearLayoutCompat content = style != null ? style.content() : pane;
        if (style != null) pane.addView(content);
        int ink = style != null ? style.palette.text : ForkThemeUtils.getTextColor();
        int dim = style != null ? style.palette.secondary : ColorPrefs.getColor(context, ColorPrefs.DATE_NORMAL);
        if (style == null) content.addView(rule(context, ink));
        io.github.muntashirakon.widget.FlowLayout details = facts(context, item, ink, dim, style);
        if (style == null || details.getChildCount() > 0) {
            if (style != null) content.addView(style.heading(R.string.amx_pane_details));
            content.addView(details);
        }
        if (style != null) {
            String note = AppNotesManager.getNote(context, item.packageName);
            if (!TextUtils.isEmpty(note) || !profiles.isEmpty()) {
                content.addView(style.heading(R.string.amx_pane_annotations));
                if (!TextUtils.isEmpty(note)) content.addView(style.fact(R.string.note, note));
                if (!profiles.isEmpty()) content.addView(style.fact(R.string.profiles, TextUtils.join(" · ", profiles)));
            }
            content.addView(style.heading(R.string.amx_pane_actions));
        }
        io.github.muntashirakon.widget.FlowLayout flow = flowLayout(context);
        List<String> placed = new ArrayList<>();
        List<String> configured = AppPanePrefs.loadVisibleOrder(context);
        for (String key : configured) {
            CharSequence title = labelFor(context, key, item);
            if (title == null) continue;
            boolean active = isLit(key, item);
            TextView pill = style != null
                    ? style.action(key, title, AppPanePrefs.iconForKey(key), active)
                    : RowPills.actionPill(context, title, AppPanePrefs.iconForKey(key), ink, active);
            if (style != null && active) {
                androidx.core.view.ViewCompat.setStateDescription(pill, context.getString(R.string.amx_pane_current_level));
            }
            pill.setOnClickListener(v -> {
                if (flow.getParent() == content && (content == pane || content.getParent() == pane)) {
                    host.onPaneAction(key, item);
                }
            });
            flow.addView(pill);
            placed.add(key);
        }
        if (style != null && placed.isEmpty()) content.addView(style.emptyActions(R.string.amx_pane_no_actions));
        content.addView(flow);
        // The registry and visible/hidden editor are unchanged. Reordering a subset only changes
        // slots that were actually available for this app; stale editors cannot overwrite new state.
        PillDragReorder.attach(flow, placed, reordered -> {
            if (flow.getParent() != content || content != pane && content.getParent() != pane) return;
            List<String> current = AppPanePrefs.loadVisibleOrder(context);
            if (!current.equals(configured)) {
                host.onPaneReordered();
                return;
            }
            List<String> visible = AppPanePolicy.mergeOrder(current, placed, reordered);
            if (!current.equals(visible)) AppPanePrefs.save(context, visible, AppPanePrefs.loadHiddenOrder(context));
            host.onPaneReordered();
        }, () -> {
            if (flow.getParent() == content && (content == pane || content.getParent() == pane)) {
                host.onPaneReordered();
            }
        });
        pane.setMinimumHeight(0);
    }

    static boolean isActionAvailable(@NonNull Context context, @NonNull String key,
                                     @NonNull ApplicationItem item) {
        return AppPanePrefs.loadVisibleOrder(context).contains(key) && labelFor(context, key, item) != null;
    }

    /**
     * Fork (白い熊, +039): the rung this app is standing on is drawn <b>filled</b>.
     *
     * <p>The same rule as {@link #labelFor}'s Freeze/Unfreeze swap, which this replaced: four
     * rungs that said nothing about where the app already sits would be less than the one pill
     * they stand in for. It is also the shelf's own language — the lit pill is both the way in
     * and the way out, and tapping it releases to rung zero.
     *
     * <p>{@code freezeLevel} is the number the row's badge shows, so the pill and the badge can
     * never disagree.
     */
    private static boolean isLit(@NonNull String key, @NonNull ApplicationItem item) {
        switch (key) {
            case "freeze_level_1": return item.freezeLevel == 1;
            case "freeze_level_2": return item.freezeLevel == 2;
            case "freeze_level_3": return item.freezeLevel == 3;
            case "freeze_level_4": return item.freezeLevel == 4;
            default: return false;
        }
    }

    /**
     * The freeze pill says which way it will go, and the note pill says whether there is one —
     * a pill that reads "Freeze" on an already-frozen app is worse than no pill.
     */
    @Nullable
    private static CharSequence labelFor(@NonNull Context context, @NonNull String key,
                                         @NonNull ApplicationItem item) {
        switch (key) {
            case "freeze":
                return context.getString(item.isFrozen ? R.string.unfreeze : R.string.freeze);
            case "open":
                // An app with no launchable activity cannot be opened; offering it would be a
                // pill that does nothing.
                return item.isInstalled && item.hasActivities
                        ? context.getString(R.string.launch_app) : null;
            case "force_stop":
                return item.isInstalled ? context.getString(R.string.force_stop) : null;
            case "freeze_level_1":
            case "freeze_level_2":
            case "freeze_level_3":
            case "freeze_level_4":
                // A rung means nothing for an app that is not installed for this user.
                return item.isInstalled ? context.getString(AppPanePrefs.titleForKey(key)) : null;
            case "uninstall":
            case "clear_data":
            case "clear_cache":
            case "save_apk":
            case "app_settings":
                return item.isInstalled ? context.getString(AppPanePrefs.titleForKey(key)) : null;
            case "backup":
                // Fork (白い熊, +120): there is nothing to back up of an app that is not here…
                return item.isInstalled ? context.getString(R.string.back_up) : null;
            case "restore":
            case "delete_backup":
            case "share_backup":
                // …and nothing to restore, delete or share without a backup. These three were
                // drawn on every row and did nothing at all on one that had neither.
                return item.backup != null ? context.getString(AppPanePrefs.titleForKey(key)) : null;
            case "reinstall":
                // Only for a system app removed for this user: its code is still on the system
                // image, so it can be brought back. A removed user app has nothing to install from.
                return !item.isInstalled && !item.isUser ? context.getString(R.string.reinstall) : null;
            case "app_launch":
                // EMUI's 起動マネージャー lists nothing for an app that is not installed.
                return item.isInstalled ? context.getString(R.string.app_launch_open) : null;
            default: {
                int res = AppPanePrefs.titleForKey(key);
                return res == 0 ? null : context.getString(res);
            }
        }
    }

    /** The facts a row has no room for, two to a line. */
    @NonNull
    private static io.github.muntashirakon.widget.FlowLayout facts(@NonNull Context context,
            @NonNull ApplicationItem item, int ink, int dim, @Nullable MaterialAppPane style) {
        io.github.muntashirakon.widget.FlowLayout flow = flowLayout(context);
        DateFormat dateFormat = DateFormat.getDateInstance(DateFormat.SHORT);
        if (style != null) {
            addFact(flow, context, R.string.version, item.versionName, ink, dim, style);
            if (item.backup != null) {
                addFact(flow, context, R.string.backup, item.backup.versionName, ink, dim, style);
            }
        }
        addFact(flow, context, R.string.size, item.totalSize != null && item.totalSize > 0
                ? Formatter.formatFileSize(context, item.totalSize) : null, ink, dim, style);
        addFact(flow, context, R.string.data_usage_msg, item.dataUsage != null && item.dataUsage > 0
                ? Formatter.formatFileSize(context, item.dataUsage) : null, ink, dim, style);
        addFact(flow, context, R.string.pane_last_used, item.lastUsageTime != null && item.lastUsageTime > 0
                ? dateFormat.format(new Date(item.lastUsageTime)) : null, ink, dim, style);
        addFact(flow, context, R.string.pane_installed, item.firstInstallTime > 0
                ? dateFormat.format(new Date(item.firstInstallTime)) : null, ink, dim, style);
        addFact(flow, context, R.string.pane_target_sdk, item.targetSdk != null
                ? String.valueOf(item.targetSdk) : null, ink, dim, style);
        addFact(flow, context, R.string.trackers, item.trackerCount != null && item.trackerCount > 0
                ? String.valueOf(item.trackerCount) : null, ink, dim, style);
        addFact(flow, context, R.string.pane_blocked, item.blockedCount != null && item.blockedCount > 0
                ? String.valueOf(item.blockedCount) : null, ink, dim, style);
        return flow;
    }

    /** A fact is only shown when it has a value; an empty one is noise, not information. */
    private static void addFact(@NonNull ViewGroup parent, @NonNull Context context, int labelRes,
                                @Nullable CharSequence value, int ink, int dim, @Nullable MaterialAppPane style) {
        if (TextUtils.isEmpty(value)) {
            return;
        }
        if (style != null) {
            parent.addView(style.fact(labelRes, value));
            return;
        }
        AppCompatTextView view = new AppCompatTextView(context);
        String label = context.getString(labelRes);
        android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder();
        int start = sb.length();
        sb.append(label).append(' ');
        sb.setSpan(new android.text.style.ForegroundColorSpan(dim), start, sb.length(),
                android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        start = sb.length();
        sb.append(value);
        sb.setSpan(new android.text.style.ForegroundColorSpan(ink), start, sb.length(),
                android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        view.setText(sb);
        view.setTextSize(12f);
        view.setSingleLine(true);
        int padH = Math.round(ForkThemeUtils.dpToPx(context, 6f));
        int padV = Math.round(ForkThemeUtils.dpToPx(context, 3f));
        view.setPadding(padH, padV, padH, padV);
        parent.addView(view);
    }

    /** A wrapping row of children, spaced the way the backup dialog's action row is. */
    @NonNull
    private static io.github.muntashirakon.widget.FlowLayout flowLayout(@NonNull Context context) {
        io.github.muntashirakon.widget.FlowLayout flow =
                new io.github.muntashirakon.widget.FlowLayout(context);
        flow.setChildSpacing(Math.round(ForkThemeUtils.dpToPx(context, 8f)));
        flow.setRowSpacing(Math.round(ForkThemeUtils.dpToPx(context, 6f)));
        return flow;
    }

    /** A hairline in the theme ink, separating the row from what it unrolled. */
    @NonNull
    private static View rule(@NonNull Context context, int ink) {
        View rule = new View(context);
        LinearLayoutCompat.LayoutParams lp = new LinearLayoutCompat.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                Math.max(1, Math.round(ForkThemeUtils.dpToPx(context, 1f))));
        lp.bottomMargin = Math.round(ForkThemeUtils.dpToPx(context, 8f));
        rule.setLayoutParams(lp);
        rule.setBackgroundColor(RowPills.withAlpha(ink, 0.35f));
        return rule;
    }
}

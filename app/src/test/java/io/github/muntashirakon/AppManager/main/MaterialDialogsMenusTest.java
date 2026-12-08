// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

import static org.junit.Assert.*;

import android.app.Activity;
import android.content.Context;
import android.content.DialogInterface;
import android.os.Looper;
import android.view.ContextThemeWrapper;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.view.menu.MenuBuilder;
import androidx.appcompat.view.menu.MenuItemImpl;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;

import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import io.github.muntashirakon.AppManager.R;
import io.github.muntashirakon.AppManager.utils.ForkDialog;
import io.github.muntashirakon.AppManager.utils.MenuPills;
import io.github.muntashirakon.dialog.DialogAppearance;
import io.github.muntashirakon.dialog.SearchableSingleChoiceDialogBuilder;
import io.github.muntashirakon.dialog.TextInputDialogBuilder;

@RunWith(RobolectricTestRunner.class)
public class MaterialDialogsMenusTest {
    private Context themedContext() {
        return new ContextThemeWrapper(RuntimeEnvironment.getApplication(), R.style.AppTheme_YellowOnBlack);
    }

    @Test
    public void appearanceIsOptOutAndDoesNotChangeOtherSkinPreferences() {
        Context host = themedContext();
        boolean old = DialogAppearance.isEnabled(host);
        boolean rows = MainLayoutPrefs.useCompactRows(host);
        boolean toolbar = MainLayoutPrefs.useCompactToolbar(host);
        boolean pane = MainLayoutPrefs.useMaterialPane(host);
        try {
            DialogAppearance.setEnabled(host, true);
            Context dialog = DialogAppearance.dialogContext(host);
            assertNotSame(host, dialog);
            assertTrue(DialogAppearance.isMaterialSurface(dialog));
            assertFalse(DialogAppearance.isMaterialSurface(host));
            assertTrue(DialogAppearance.isMaterialSurface(ForkDialog.standardBuilder(host).getContext()));
            assertFalse(DialogAppearance.isMaterialSurface(ForkDialog.builder(host).getContext()));
            int theme = MenuPills.popupTheme(host, 0);
            assertNotEquals(0, theme);
            assertTrue(DialogAppearance.isMaterialSurface(new ContextThemeWrapper(host, theme)));
            DialogAppearance.setEnabled(host, false);
            assertSame(host, DialogAppearance.dialogContext(host));
            assertFalse(DialogAppearance.isMaterialSurface(ForkDialog.standardBuilder(host).getContext()));
            assertEquals(123, MenuPills.popupTheme(host, 123));
            assertEquals(rows, MainLayoutPrefs.useCompactRows(host));
            assertEquals(toolbar, MainLayoutPrefs.useCompactToolbar(host));
            assertEquals(pane, MainLayoutPrefs.useMaterialPane(host));
        } finally {
            DialogAppearance.setEnabled(host, old);
        }
    }

    @Test
    public void explicitConfirmationOnlyAndOriginalCallbacksSurviveBothSkins() {
        ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class);
        Activity host = controller.get();
        host.setTheme(R.style.AppTheme_YellowOnBlack);
        controller.setup();
        boolean old = DialogAppearance.isEnabled(host);
        try {
            for (boolean enabled : new boolean[]{true, false}) {
                DialogAppearance.setEnabled(host, enabled);
                AtomicInteger confirmed = new AtomicInteger();
                AtomicInteger cancelled = new AtomicInteger();
                AlertDialog dialog = ForkDialog.standardBuilder(host).setTitle("Confirm")
                        .setMessage("Explicit permission required")
                        .setPositiveButton("Allow", (d, w) -> confirmed.incrementAndGet())
                        .setNegativeButton("No", (d, w) -> cancelled.incrementAndGet()).create();
                dialog.show();
                dialog.getButton(DialogInterface.BUTTON_NEGATIVE).performClick();
                Shadows.shadowOf(Looper.getMainLooper()).idle();
                assertEquals(0, confirmed.get());
                assertEquals(1, cancelled.get());
                dialog = ForkDialog.standardBuilder(host).setMessage("Confirm")
                        .setPositiveButton("Allow", (d, w) -> confirmed.incrementAndGet())
                        .setOnCancelListener(d -> cancelled.incrementAndGet()).create();
                dialog.show();
                dialog.cancel();
                Shadows.shadowOf(Looper.getMainLooper()).idle();
                assertEquals(0, confirmed.get());
                assertEquals(2, cancelled.get());
                dialog = ForkDialog.standardBuilder(host).setMessage("Confirm")
                        .setPositiveButton("Allow", (d, w) -> confirmed.incrementAndGet()).create();
                dialog.show();
                dialog.getButton(DialogInterface.BUTTON_POSITIVE).performClick();
                Shadows.shadowOf(Looper.getMainLooper()).idle();
                assertEquals(1, confirmed.get());
            }
        } finally {
            DialogAppearance.setEnabled(host, old);
            controller.pause().stop().destroy();
        }
    }

    @Test
    public void batchConfirmationShowsEveryTargetAndCancelCannotDispatch() {
        ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class);
        Activity host = controller.get();
        host.setTheme(R.style.AppTheme_YellowOnBlack);
        controller.setup();
        boolean old = DialogAppearance.isEnabled(host);
        try {
            DialogAppearance.setEnabled(host, true);
            AtomicInteger operations = new AtomicInteger();
            BatchConfirmDialog batch = new BatchConfirmDialog(host, "Confirm two apps", "Cannot be undone",
                    android.R.string.ok, Arrays.asList(new String[]{"One", "com.example.one"},
                    new String[]{"Two", "com.example.two"}), operations::incrementAndGet);
            AlertDialog dialog = batch.createMaterialDialog();
            dialog.show();
            TextView message = dialog.findViewById(android.R.id.message);
            assertNotNull(message);
            assertTrue(message.getText().toString().contains("Cannot be undone"));
            assertTrue(message.getText().toString().contains("com.example.one"));
            assertTrue(message.getText().toString().contains("com.example.two"));
            dialog.getButton(DialogInterface.BUTTON_NEGATIVE).performClick();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertEquals(0, operations.get());
            dialog = batch.createMaterialDialog();
            dialog.show();
            dialog.getButton(DialogInterface.BUTTON_POSITIVE).performClick();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertEquals(1, operations.get());
        } finally {
            DialogAppearance.setEnabled(host, old);
            controller.pause().stop().destroy();
        }
    }

    @Test
    public void themedTextInputAndSingleChoiceDeliverExistingValues() {
        ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class);
        Activity host = controller.get();
        host.setTheme(R.style.AppTheme_YellowOnBlack);
        controller.setup();
        boolean old = DialogAppearance.isEnabled(host);
        try {
            DialogAppearance.setEnabled(host, true);
            AtomicReference<String> input = new AtomicReference<>();
            AlertDialog dialog = new TextInputDialogBuilder(host, "Name").setInputText("app-name")
                    .setCheckboxLabel("Include").setChecked(true)
                    .setPositiveButton("Save", (d, w, text, checked) -> input.set(text + ":" + checked)).create();
            dialog.show();
            assertTrue(DialogAppearance.isMaterialSurface(dialog.getContext()));
            assertTrue(DialogAppearance.isMaterialSurface(dialog.findViewById(android.R.id.input).getContext()));
            dialog.getButton(DialogInterface.BUTTON_POSITIVE).performClick();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertEquals("app-name:true", input.get());
            AtomicReference<String> selected = new AtomicReference<>();
            dialog = new SearchableSingleChoiceDialogBuilder<>(host, Arrays.asList("a", "b"),
                    new CharSequence[]{"First", "Second"}).setSelection("b")
                    .addDisabledItems(Collections.singletonList("a"))
                    .setPositiveButton("Select", (d, w, item) -> selected.set(item)).create();
            dialog.show();
            dialog.getButton(DialogInterface.BUTTON_POSITIVE).performClick();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertEquals("b", selected.get());
        } finally {
            DialogAppearance.setEnabled(host, old);
            controller.pause().stop().destroy();
        }
    }

    @Test
    @android.annotation.SuppressLint("RestrictedApi")
    public void materialSortAndReverseKeepIndependentMenuActions() {
        Context host = themedContext();
        MenuBuilder menu = new MenuBuilder(host);
        LinkedHashMap<Integer, Integer> sorts = new LinkedHashMap<>();
        sorts.put(42, android.R.string.ok);
        sorts.put(-5, android.R.string.cancel);
        AtomicInteger sort = new AtomicInteger(100);
        AtomicReference<Boolean> reverse = new AtomicReference<>();
        SortMenuPopup.populateMaterialMenu(menu, sorts, -5, true, new SortMenuPopup.Listener() {
            @Override public void onListSort(int value) { sort.set(value); }
            @Override public void onReverseToggled(boolean value) { reverse.set(value); }
        });
        assertEquals(3, menu.size());
        assertTrue(((MenuItemImpl) menu.getItem(0)).isExclusiveCheckable());
        assertTrue(menu.getItem(1).isChecked());
        assertTrue(menu.getItem(2).isChecked());
        assertNotEquals(menu.getItem(1).getGroupId(), menu.getItem(2).getGroupId());
        assertEquals(100, sort.get());
        assertNull(reverse.get());
        assertTrue(menu.performIdentifierAction(menu.getItem(0).getItemId(), 0));
        assertEquals(42, sort.get());
        assertNull(reverse.get());
        assertTrue(menu.performIdentifierAction(menu.getItem(2).getItemId(), 0));
        assertEquals(Boolean.FALSE, reverse.get());
        assertEquals(42, sort.get());
        menu.getItem(1).setEnabled(false);
        assertFalse(menu.performIdentifierAction(menu.getItem(1).getItemId(), 0));
        assertEquals(42, sort.get());
    }
}

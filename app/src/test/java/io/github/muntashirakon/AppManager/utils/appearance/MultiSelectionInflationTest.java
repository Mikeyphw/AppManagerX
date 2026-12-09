// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.utils.appearance;

import android.app.Application;
import android.content.Context;
import android.content.res.ColorStateList;
import android.view.ContextThemeWrapper;
import android.view.LayoutInflater;
import android.view.View;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import io.github.muntashirakon.AppManager.R;
import io.github.muntashirakon.multiselection.MultiSelectionActionsView;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;

@RunWith(RobolectricTestRunner.class)
@Config(application = Application.class)
public class MultiSelectionInflationTest {
    @Test
    public void selectionPanelInflatesWithLiteralAndResourceThemeColors() {
        int[] themes = {R.style.AppTheme_AmxMaterial_Light, R.style.AppTheme_AmxMaterial_Dark,
                R.style.AppTheme_AmxMaterial_Black, R.style.AppTheme_YellowOnBlack, io.github.muntashirakon.ui.R.style.AppTheme};
        for (int theme : themes) {
            Context context = new ContextThemeWrapper(RuntimeEnvironment.getApplication(), theme);
            View panel = LayoutInflater.from(context).inflate(
                    io.github.muntashirakon.ui.R.layout.view_selection_panel, null, false);
            MultiSelectionActionsView actions = panel.findViewById(io.github.muntashirakon.ui.R.id.selection_actions);
            assertNotNull(actions);
            ColorStateList actual = actions.createDefaultColorStateList(android.R.attr.textColorSecondary);
            assertNotNull(actual);
            android.content.res.TypedArray attrs = actions.getContext().obtainStyledAttributes(new int[]{
                    android.R.attr.textColorSecondary, androidx.appcompat.R.attr.colorPrimary});
            try {
                ColorStateList base = attrs.getColorStateList(0);
                ColorStateList primary = attrs.getColorStateList(1);
                assertNotNull(base);
                assertNotNull(primary);
                assertEquals(base.getDefaultColor(), actual.getDefaultColor());
                int[] disabled = {-android.R.attr.state_enabled};
                assertEquals(base.getColorForState(disabled, base.getDefaultColor()),
                        actual.getColorForState(disabled, actual.getDefaultColor()));
                assertEquals(primary.getDefaultColor(), actual.getColorForState(
                        new int[]{android.R.attr.state_enabled, android.R.attr.state_checked}, 0));
            } finally {
                attrs.recycle();
            }
        }
    }

    @Test
    public void brandedAuthenticationLayoutRetainsStatusAndVersion() {
        Context context = new ContextThemeWrapper(RuntimeEnvironment.getApplication(), R.style.AppTheme_AmxMaterial_Light);
        View layout = LayoutInflater.from(context).inflate(R.layout.activity_authentication, null, false);
        assertNotNull(layout.findViewById(R.id.state_name));
        assertNotNull(layout.findViewById(R.id.version));
        assertNotNull(((android.widget.ImageView) layout.findViewById(R.id.icon)).getDrawable());
    }
}

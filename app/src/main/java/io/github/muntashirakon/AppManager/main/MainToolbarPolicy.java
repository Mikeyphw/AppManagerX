// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

/** Reserve space for search and overflow before promoting any optional actions. */
final class MainToolbarPolicy {
    private MainToolbarPolicy() {}

    // A very narrow panel gets search + overflow only. Filter becomes a direct action
    // on ordinary phone widths; sort is promoted on wide/expanded windows.
    static int directActions(int widthDp) {
        if (widthDp >= 600) return 2;
        if (widthDp >= 360) return 1;
        return 0;
    }
}

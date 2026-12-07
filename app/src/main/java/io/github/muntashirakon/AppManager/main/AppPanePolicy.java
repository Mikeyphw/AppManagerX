// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.muntashirakon.AppManager.main;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Shared presentation policy: no permission checks or application operations belong here. */
final class AppPanePolicy {
    private AppPanePolicy() {}

    static boolean destructive(String key) {
        return "uninstall".equals(key) || "clear_data".equals(key)
                || "clear_cache".equals(key) || "delete_backup".equals(key);
    }

    static int actionInk(CompactRowPalette palette, String key, boolean active) {
        if (active) return palette.surface;
        return destructive(key) ? palette.warning : palette.accent;
    }

    static int actionFill(CompactRowPalette palette, boolean active) {
        return active ? palette.accent : palette.surface;
    }

    /** Reorder only displayed slots. Unavailable actions keep their exact configured positions. */
    static List<String> mergeOrder(List<String> configured, List<String> placed, List<String> reordered) {
        Set<String> keys = new HashSet<>(placed);
        if (keys.size() != placed.size() || reordered.size() != placed.size()
                || !keys.equals(new HashSet<>(reordered))
                || !new HashSet<>(configured).containsAll(keys)
                || new HashSet<>(configured).size() != configured.size()) {
            return new ArrayList<>(configured);
        }
        // A different preference editor or migration may have changed the order during drag.
        List<String> currentPlaced = new ArrayList<>();
        for (String key : configured) if (keys.contains(key)) currentPlaced.add(key);
        if (!currentPlaced.equals(placed)) return new ArrayList<>(configured);
        List<String> result = new ArrayList<>(configured.size());
        int index = 0;
        for (String key : configured) result.add(keys.contains(key) ? reordered.get(index++) : key);
        return result;
    }
}

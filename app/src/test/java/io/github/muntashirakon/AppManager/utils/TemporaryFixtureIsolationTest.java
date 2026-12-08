// SPDX-License-Identifier: GPL-3.0-or-later

package io.github.muntashirakon.AppManager.utils;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.junit.runner.Description;
import org.junit.runners.model.Statement;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public class TemporaryFixtureIsolationTest {
    @Test
    public void identicalFixtureNamesRemainIsolatedDuringCleanup() throws Throwable {
        TemporaryFolder debug = TemporaryFolder.builder().assureDeletion().build();
        TemporaryFolder release = TemporaryFolder.builder().assureDeletion().build();
        Statement body = new Statement() {
            @Override
            public void evaluate() throws Throwable {
                Path releaseRoot = release.getRoot().toPath();
                Path releaseFragment = Files.write(releaseRoot.resolve("AppManager_v2.5.22.apks.0"), "release".getBytes(StandardCharsets.UTF_8));
                Path releaseTest = Files.createDirectories(releaseRoot.resolve("test"));
                Path releasePlain = Files.write(releaseTest.resolve("plain.txt"), "release".getBytes(StandardCharsets.UTF_8));
                File[] debugRoot = new File[1];
                debug.apply(new Statement() {
                    @Override
                    public void evaluate() throws Throwable {
                        debugRoot[0] = debug.getRoot();
                        assertNotEquals(release.getRoot(), debugRoot[0]);
                        Path path = debugRoot[0].toPath();
                        Files.write(path.resolve("AppManager_v2.5.22.apks.0"), "debug".getBytes(StandardCharsets.UTF_8));
                        Files.write(Files.createDirectories(path.resolve("test")).resolve("plain.txt"), "debug".getBytes(StandardCharsets.UTF_8));
                        assertEquals("release", new String(Files.readAllBytes(releaseFragment), StandardCharsets.UTF_8));
                    }
                }, Description.EMPTY).evaluate();
                assertFalse(debugRoot[0].exists());
                assertTrue(Files.isDirectory(releaseRoot));
                assertEquals("release", new String(Files.readAllBytes(releaseFragment), StandardCharsets.UTF_8));
                assertEquals("release", new String(Files.readAllBytes(releasePlain), StandardCharsets.UTF_8));
            }
        };
        release.apply(body, Description.EMPTY).evaluate();
        assertFalse(release.getRoot().exists());
    }

    @Test
    public void cleanupRunsAfterFixtureSetupFailure() {
        TemporaryFolder workspace = TemporaryFolder.builder().assureDeletion().build();
        File[] root = new File[1];
        IOException failure = assertThrows(IOException.class, () -> workspace.apply(new Statement() {
            @Override
            public void evaluate() throws Throwable {
                root[0] = workspace.getRoot();
                Files.write(root[0].toPath().resolve("partial.tar.gz.0"), "partial".getBytes(StandardCharsets.UTF_8));
                throw new IOException("simulated setup failure");
            }
        }, Description.EMPTY).evaluate());
        assertEquals("simulated setup failure", failure.getMessage());
        assertFalse(root[0].exists());
    }
}

/*
 * This file is a part of the Raknetify project, licensed under MIT.
 *
 * Copyright (c) 2022-2025 ishland
 * Copyright (c) 2026 pjscruggs
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in
 * all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 * THE SOFTWARE.
 */

package com.ishland.raknetify.legacy;

/** Coordinates the two optional UDP listeners without changing the saved Sable configuration. */
public final class SablePorts {
    /** Only the injected listener calls this policy. */
    private SablePorts() {}

    /**
     * Uses Sable's normal game-connection fallback when RakNet needs the same fixed UDP port. Port
     * zero lets the OS choose independent ephemeral sockets.
     *
     * @param disabled whether Sable already disabled its separate UDP pipeline
     * @param port Minecraft listener port requested before TCP binding
     * @return whether to skip Sable's UDP bootstrap for this listener
     */
    public static boolean disableSeparateUdp(final boolean disabled, final int port) {
        if (disabled
                || port == 0
                || Integer.getInteger("raknetify.fabric.portOverride", port) != port) {
            return disabled;
        }
        System.getLogger(SablePorts.class.getName())
                .log(
                        System.Logger.Level.INFO,
                        "Raknetify2 is using UDP port {0,number,#}. Sable will use the game"
                                + " connection.",
                        port);
        return true;
    }
}

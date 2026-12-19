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

package com.ishland.raknetify.common.util;

import java.io.IOException;
import java.net.BindException;

/** Handles UDP port contention separately from fatal listener configuration failures. */
public final class UdpBindFailure {
    /** Shared by the native and Fabric listener hooks. */
    private UdpBindFailure() {}

    /**
     * Reports the affected UDP port and leaves the normal TCP startup path intact. Netty's Linux
     * epoll transport reports EADDRINUSE as a native IOException instead of BindException.
     *
     * @param failure failure from the companion UDP bind only
     * @param port requested UDP port
     * @return whether this endpoint can continue without the optional listener
     */
    public static boolean occupied(final IOException failure, final int port) {
        String reason = failure.getMessage();
        if (reason == null
                || !reason.contains("Address already in use")
                || !(failure instanceof BindException || reason.startsWith("bind("))) {
            return false;
        }
        System.getLogger(UdpBindFailure.class.getName())
                .log(
                        System.Logger.Level.WARNING,
                        ConsoleMessages.text(
                                "bind_error",
                                port
                                        + " ("
                                        + reason
                                        + "). TCP only. -Draknetify.fabric.portOverride=<port>"));
        return true;
    }
}

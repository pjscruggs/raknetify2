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

package com.ishland.raknetify.legacy.mixin;

import org.jspecify.annotations.Nullable;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.mixin.extensibility.IMixinInfo;

import java.util.List;
import java.util.Set;

/** Adapts Sable's optional UDP guard after Mixin has assigned its handler a generated name. */
public final class SableListenerPlugin implements IMixinConfigPlugin {
    /**
     * No setup is needed before Minecraft listener transformation.
     *
     * @param mixinPackage configured mixin package
     */
    @Override
    public void onLoad(final String mixinPackage) {}

    /**
     * Keeps the native loader's mapping configuration.
     *
     * @return null to use the default map
     */
    @Override
    public @Nullable String getRefMapperConfig() {
        return null;
    }

    /**
     * Keeps all existing Raknetify2 mixins active.
     *
     * @param targetClassName game target
     * @param mixinClassName requested mixin
     * @return true for every declared mixin
     */
    @Override
    public boolean shouldApplyMixin(final String targetClassName, final String mixinClassName) {
        return true;
    }

    /**
     * Leaves target ownership to the configured mixins.
     *
     * @param myTargets listener targets, unchanged
     * @param otherTargets other configurations' targets, unchanged
     */
    @Override
    public void acceptTargets(final Set<String> myTargets, final Set<String> otherTargets) {}

    /**
     * Adds no dynamic listener classes.
     *
     * @return null to use the JSON mixin list
     */
    @Override
    public @Nullable List<String> getMixins() {
        return null;
    }

    /**
     * Leaves bytecode changes to the selected listener injections.
     *
     * @param targetClassName native class name
     * @param targetClass native class node, unchanged
     * @param mixinClassName selected listener name
     * @param mixinInfo mixin metadata, unchanged
     */
    @Override
    public void preApply(
            final String targetClassName,
            final ClassNode targetClass,
            final String mixinClassName,
            final IMixinInfo mixinInfo) {}

    /**
     * Scopes Sable compatibility to the native listener, leaving memory channels untouched.
     *
     * @param targetClassName native class name
     * @param targetClass transformed Minecraft class
     * @param mixinClassName selected listener name
     * @param mixinInfo mixin metadata, unchanged
     */
    @Override
    public void postApply(
            final String targetClassName,
            final ClassNode targetClass,
            final String mixinClassName,
            final IMixinInfo mixinInfo) {
        if (!mixinClassName.endsWith(".ServerListenerMixin")) {
            return;
        }
        for (MethodNode method : targetClass.methods) {
            if (method.name.endsWith("$sable$startTcpServerListener")
                    && "(Ljava/net/InetAddress;ILorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V"
                            .equals(method.desc)
                    && (method.access & Opcodes.ACC_STATIC) == 0) {
                adaptGuard(method);
            }
        }
    }

    /**
     * Combines Sable's existing disable flag with the requested port. Only the known config read is
     * eligible, so unrelated booleans and other mods' listeners retain their behavior.
     *
     * @param method merged Sable listener callback
     */
    private static void adaptGuard(final MethodNode method) {
        boolean readingFlag = false;
        for (AbstractInsnNode instruction : method.instructions) {
            if (instruction instanceof FieldInsnNode field) {
                readingFlag =
                        "dev/ryanhcode/sable/SableConfig".equals(field.owner)
                                && "DISABLE_UDP_PIPELINE".equals(field.name);
            }
            if (readingFlag
                    && instruction instanceof MethodInsnNode call
                    && "java/lang/Boolean".equals(call.owner)
                    && "booleanValue".equals(call.name)
                    && "()Z".equals(call.desc)) {
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
                guard.add(
                        new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "com/ishland/raknetify/legacy/SablePorts",
                                "disableSeparateUdp",
                                "(ZI)Z",
                                false));
                method.instructions.insert(call, guard);
                return;
            }
        }
    }
}

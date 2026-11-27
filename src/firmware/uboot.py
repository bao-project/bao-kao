"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
U-Boot firmware download, build, and configuration helpers.
"""

from __future__ import annotations

import os
import shutil

from utils.process import run_command, setup_framework_path, get_print_log  # pylint: disable=import-error

CUR_DIR = os.path.dirname(os.path.abspath(__file__))

setup_framework_path()
print_log = get_print_log()


class Uboot:
    """Build U-Boot firmware artifacts for supported platforms."""

    def __init__(self, firmware_dir):
        """Initialize source paths and supported platform mappings."""
        self.firmware_dir = firmware_dir
        self.git_repo = "https://github.com/u-boot/u-boot.git"
        self.uboot_version = "v2025.10"
        self.src_dir = os.path.join(firmware_dir, f"uboot-{self.uboot_version}")

        self.defconfig_map = {
            "qemu-aarch64-virt": "qemu_arm64_defconfig",
            "fvp-a": "vexpress_aemv8a_semi_defconfig",
            "fvp-a-aarch32": "vexpress_aemv8a_semi_defconfig",
            "zcu104": "xilinx_zynqmp_virt_defconfig",
        }

    def fetch_sources(self, patch=None):
        """Clone the U-Boot sources, and patch them, if they are not already present."""
        if os.path.isdir(self.src_dir):
            print_log("INFO", "U-Boot source already exists", tab_level=2)
            return

        # under another name until it is patched: a tree that exists is a tree ready to build
        staging = self.src_dir + ".part"
        shutil.rmtree(staging, ignore_errors=True)
        print_log("INFO", f"Cloning U-Boot {self.uboot_version}...", tab_level=2)
        run_command(
            ["git", "clone", "--depth", "1", "--branch", self.uboot_version, self.git_repo, staging]
        )
        if patch:
            print_log("INFO", f"Applying U-Boot patch: {patch}", tab_level=2)
            run_command(["git", "apply", patch], cwd=staging)
        os.rename(staging, self.src_dir)

    def build(self, platform, toolchain):
        """Build U-Boot for the selected platform."""
        if platform not in self.defconfig_map:
            raise ValueError(f"Unsupported platform: {platform}")

        defconfig = self.defconfig_map[platform]
        env = os.environ.copy()
        env["CROSS_COMPILE"] = toolchain

        # a patched tree is that platform's own
        patch_path = os.path.join(CUR_DIR, "patches", platform, "u-boot.patch")
        if os.path.isfile(patch_path):
            self.src_dir = os.path.join(self.firmware_dir, f"uboot-{self.uboot_version}-{platform}")
            self.fetch_sources(patch_path)
        else:
            self.fetch_sources()

        print_log("INFO", f"Applying defconfig for {platform}: {defconfig}", tab_level=2)
        run_command(["make", defconfig], cwd=self.src_dir, env=env)

        frag_base = os.path.join(CUR_DIR, "configs", f"{platform}.cfg")
        frag_list = [frag_base] if os.path.isfile(frag_base) else []

        if frag_list:
            print_log("INFO", f"Merging U-Boot config fragment(s): {frag_list}", tab_level=2)
            run_command(
                ["bash", "scripts/kconfig/merge_config.sh", "-m", ".config", *frag_list],
                cwd=self.src_dir,
                env=env,
            )
            run_command(["make", "olddefconfig"], cwd=self.src_dir, env=env)

        print_log("INFO", f"Building U-Boot for platform {platform}...", tab_level=2)
        run_command(["make", f"-j{os.cpu_count()}"], cwd=self.src_dir, env=env)

        print_log("INFO", f"U-Boot built successfully for {platform}.", tab_level=2)
        return os.path.join(self.src_dir, "u-boot.bin")


uboot = Uboot  # pylint: disable=invalid-name

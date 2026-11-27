"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
U-Boot firmware download, build, and configuration helpers.
"""

from __future__ import annotations

import os

from utils.process import run_command, setup_framework_path, get_print_log  # pylint: disable=import-error
from utils.cache import SourceTree, Step, file_digest, toolchain_id  # pylint: disable=import-error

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

    def fetch_sources(self, platform=None):
        """Have the U-Boot tree for the platform; a patched tree is that platform's own."""
        patch = os.path.join(CUR_DIR, "patches", platform or "", "u-boot.patch")
        patches = [patch] if os.path.isfile(patch) else []
        if patches:
            self.src_dir = os.path.join(
                self.firmware_dir, f"uboot-{self.uboot_version}-{platform}"
            )
        return SourceTree(self.src_dir, self.git_repo, self.uboot_version, patches).ensure()

    def build(self, platform, toolchain):
        """Build U-Boot for the selected platform."""
        if platform not in self.defconfig_map:
            raise ValueError(f"Unsupported platform: {platform}")

        defconfig = self.defconfig_map[platform]
        env = os.environ.copy()
        env["CROSS_COMPILE"] = toolchain

        tree = self.fetch_sources(platform)
        frag_base = os.path.join(CUR_DIR, "configs", f"{platform}.cfg")
        uboot_bin = os.path.join(self.src_dir, "u-boot.bin")
        step = Step(
            self.src_dir + ".build",
            [tree.state(), platform, defconfig, file_digest(frag_base), toolchain_id(toolchain)],
            [uboot_bin],
        )
        if step.fresh():
            print_log("INFO", f"U-Boot for {platform} is up to date.", tab_level=2)
            return uboot_bin
        step.stale()

        print_log("INFO", f"Applying defconfig for {platform}: {defconfig}", tab_level=2)
        run_command(["make", defconfig], cwd=self.src_dir, env=env)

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

        step.done()
        print_log("INFO", f"U-Boot built successfully for {platform}.", tab_level=2)
        return uboot_bin


uboot = Uboot  # pylint: disable=invalid-name

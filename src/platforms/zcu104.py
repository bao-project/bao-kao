"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
Platform support for the Xilinx ZCU104 target.
"""

# pylint: disable=duplicate-code
import importlib
import os
import shutil
import sys
import subprocess

CUR_DIR = os.path.dirname(os.path.abspath(__file__))

for _p in (
    os.path.abspath(os.path.join(CUR_DIR, "../toolchains")),
    os.path.abspath(os.path.join(CUR_DIR, "../firmware")),
    os.path.abspath(os.path.join(CUR_DIR, "../")),
):
    if _p not in sys.path:
        sys.path.append(_p)

aarch64_none_elf = getattr(importlib.import_module("aarch64_none_elf"), "aarch64_none_elf")
generic_platform = getattr(importlib.import_module("generic_platform"), "generic_platform")
uboot = getattr(importlib.import_module("uboot"), "uboot")
uboot_net_boot = getattr(importlib.import_module("lab.boot"), "uboot_net_boot")
uboot_jtag_boot = getattr(importlib.import_module("lab.boot"), "uboot_jtag_boot")

TIMER_FREQ = 100_000_000  # Hz
CPU_FREQ = 1_200_000_000  # Hz


class zcu104(generic_platform):  # pylint: disable=invalid-name,too-many-instance-attributes
    """Platform definition for the Xilinx ZCU104 board."""

    def __init__(self, wrkdir):
        """
        Initialize platform paths, toolchain data, and firmware settings.

        Args:
            wrkdir (str): Framework working directory.
        """
        super().__init__(wrkdir)
        self.firmware_dir = f"{wrkdir}/platforms/firmware"
        self.firmware = {}
        self.prebuilt_firmware = "https://github.com/Xilinx/soc-prebuilt-firmware.git"
        self.prebuilt_firmware_version = "xlnx_rel_v2023.1"
        self.toolchain = f"{wrkdir}/toolchains/aarch64-none-elf"
        self.toolchain_prefix = "aarch64-none-elf-"
        self.architecture = "aarch64"
        self.irq_flags = {'GIC_version': "GICV2"}
        self.cpu_freq = CPU_FREQ
        self.timer_freq = TIMER_FREQ
        self.platform_name = "zcu104"
        self.firmware_image = f"{self.firmware_dir}/prebuilt_firmware/zcu104-zynqmp/BOOT.bin"
        self.load_addr = "0x200000"

        os.makedirs(self.firmware_dir, exist_ok=True)

    def setup_platform(self): # pylint: disable=no-self-use
        """Perform any platform-specific setup steps."""
        return

    def build_toolchain(self):
        """Install the AArch64 bare-metal toolchain for the current host."""
        host_architecture = subprocess.check_output(
            ["uname", "-m"]
        ).decode().strip()
        toolchain_instance = aarch64_none_elf(self.toolchain, host_architecture)
        self.toolchain = toolchain_instance.install()

    def build_firmware(self, _run_bin=None, _interrupt_flags=None):
        """Build U-Boot and wrap it with the prebuilt Xilinx firmware into BOOT.bin."""
        uboot_instance = uboot(self.firmware_dir)
        uboot_bin = uboot_instance.build("zcu104", self.toolchain)
        uboot_elf = uboot_bin.replace(".bin", ".elf")

        clone_cmd = [
            "git", "clone",
            "--branch", self.prebuilt_firmware_version,
            self.prebuilt_firmware,
            f"{self.firmware_dir}/prebuilt_firmware",
        ]

        prebuilt_dir = f"{self.firmware_dir}/prebuilt_firmware"
        if os.path.exists(prebuilt_dir):
            shutil.rmtree(prebuilt_dir)

        super().run_command(clone_cmd, cwd=self.firmware_dir, log_tab_level=2).wait()

        boot_bin_path = f"{self.firmware_dir}/prebuilt_firmware/zcu104-zynqmp"
        shutil.copy(uboot_elf, os.path.join(boot_bin_path, "u-boot.elf"))

        bootgen_cmd = [
            "bootgen",
            "-arch", "zynqmp",
            "-image", "bootgen.bif",
            "-w",
            "-o", self.firmware_image,
        ]
        super().run_command(bootgen_cmd, cwd=boot_bin_path, log_tab_level=2).wait()

    def lg_boot(self, session, run_bin, _guests_bins=None, _hypervisor=None):
        """Power cycle the lab board and load run_bin, over JTAG or through U-Boot."""
        session.power().cycle()
        if session.loader() is not None:
            firmware = os.path.dirname(self.firmware_image)
            uboot_jtag_boot(session, run_bin, self.load_addr, firmware)
        else:
            uboot_net_boot(session, run_bin, self.load_addr)

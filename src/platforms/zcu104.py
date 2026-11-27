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
_cache = importlib.import_module("utils.cache")
print_log = getattr(importlib.import_module("constants"), "print_log")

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
        self.boot_dir = f"{self.firmware_dir}/zcu104"
        self.firmware_image = f"{self.boot_dir}/BOOT.bin"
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

        prebuilt = _cache.SourceTree(
            f"{self.firmware_dir}/prebuilt_firmware-{self.prebuilt_firmware_version}",
            self.prebuilt_firmware,
            self.prebuilt_firmware_version,
        ).ensure()
        step = _cache.Step(
            self.boot_dir + ".build",
            [prebuilt.state(), _cache.file_digest(uboot_elf)],
            [self.firmware_image],
        )
        if step.fresh():
            print_log("INFO", "BOOT.bin is up to date.", tab_level=2)
            return
        step.stale()

        # assembled outside the fetched tree, whose u-boot.elf is replaced
        shutil.rmtree(self.boot_dir, ignore_errors=True)
        shutil.copytree(os.path.join(prebuilt.path, "zcu104-zynqmp"), self.boot_dir)
        shutil.copy(uboot_elf, os.path.join(self.boot_dir, "u-boot.elf"))

        bootgen_cmd = [
            "bootgen",
            "-arch", "zynqmp",
            "-image", "bootgen.bif",
            "-w",
            "-o", self.firmware_image,
        ]
        bootgen = super().run_command(bootgen_cmd, cwd=self.boot_dir, log_tab_level=2)
        _, errors = bootgen.communicate()
        if bootgen.returncode != 0:
            raise RuntimeError(f"bootgen failed:\n{errors.strip()}")
        step.done()

    def lg_boot(self, session, run_bin, _guests_bins=None, _hypervisor=None):
        """Boot the board into run_bin; the firmware is for boards loaded over JTAG."""
        session.boot([(run_bin, self.load_addr)], firmware=os.path.dirname(self.firmware_image))

"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
Platform support for the TC4 target.
"""

import importlib
import shutil
import subprocess
import os
import sys

cur_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.abspath(os.path.join(cur_dir, "../firmware")))

sys.path.append(os.path.abspath(os.path.join(cur_dir, "../toolchains")))
sys.path.append(os.path.abspath(os.path.join(cur_dir, "../")))
tricore_elf = getattr(importlib.import_module("tricore_elf"), "tricore_elf")
from generic_platform import generic_platform, guest_elfs  # pylint: disable=wrong-import-position
from lab.boot import debugger_boot  # pylint: disable=wrong-import-position

TIMER_FREQ = 50000000   # Hz — AURIX TC4x STM
CPU_FREQ   = 100000000   # Hz — AURIX TC4x TriCore

class tc4dx(generic_platform):  # pylint: disable=invalid-name,too-many-instance-attributes
    """TC4DX platform support class."""
    def __init__(self, wrkdir):
        super().__init__(wrkdir)
        self.firmware_dir = f"{wrkdir}/platforms/firmware"
        self.firmware = {}
        self.toolchain = f"{wrkdir}/toolchains/tricore_elf"
        self.toolchain_prefix = "tricore-elf-"
        self.architecture = "tc4"
        self.cpu_freq = CPU_FREQ
        self.timer_freq = TIMER_FREQ
        self.is_emulated = False

        if not os.path.exists(self.firmware_dir):
            os.makedirs(self.firmware_dir)

    def setup_platform(self): # pylint: disable=no-self-use
        """Perform any necessary setup for the platform."""
        return

    def build_toolchain(self):
        """Build the toolchain for the platform."""
        host_architecture = subprocess.check_output(["uname", "-m"]).decode().strip()
        toolchain_instance = tricore_elf(self.toolchain, host_architecture)
        self.toolchain = toolchain_instance.install()

    def build_firmware(self, run_bin=None, interrupt_flags=None): # pylint: disable=no-self-use disable=unused-argument
        """Build the firmware for the platform."""
        return

    def lg_boot(self, session, run_bin, guests_bins=None, hypervisor=None):
        """Power cycle the board, flash the run image through TRACE32 and start it."""
        images = []
        if hypervisor is not None and hypervisor != "standalone":
            run_img = os.path.join(self.firmware_dir, "run.elf")
            shutil.copy(run_bin.replace(".bin", ".elf"), run_img)
            images.append(run_img)
        images += guest_elfs(guests_bins)
        debugger_boot(session, os.path.join(cur_dir, "tc4dx", "t32.cmm"), images)

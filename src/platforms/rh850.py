"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
Platform support for the RH850 target.
"""

# pylint: disable=duplicate-code
import os
import subprocess
import sys

cur_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.abspath(os.path.join(cur_dir, "../firmware")))
sys.path.append(os.path.abspath(os.path.join(cur_dir, "../toolchains")))
sys.path.append(os.path.abspath(os.path.join(cur_dir, "../")))

from v850_elf import v850_elf  # pylint: disable=wrong-import-position
from generic_platform import generic_platform  # pylint: disable=wrong-import-position
from lab.boot import flash_boot  # pylint: disable=wrong-import-position


class rh850(generic_platform):  # pylint: disable=invalid-name
    """Platform definition for the RH850 target."""

    def __init__(self, wrkdir):
        """
        Initialize platform paths and toolchain configuration.

        Args:
            wrkdir (str): Working directory used by the framework.
        """
        super().__init__(wrkdir)
        self.firmware_dir = f"{wrkdir}/platforms/firmware"
        self.firmware = {}
        self.toolchain = f"{wrkdir}/toolchains/v850_elf"
        self.toolchain_prefix = "v850-elf-"
        self.architecture = "rh850"

        if not os.path.exists(self.firmware_dir):
            os.makedirs(self.firmware_dir)

    @staticmethod
    def setup_platform():
        """Perform any platform-specific setup steps."""

    def build_toolchain(self):
        """Install the V850 toolchain for the current host."""
        host_architecture = subprocess.check_output(
            ["uname", "-m"]
        ).decode().strip()
        toolchain_instance = v850_elf(self.toolchain, host_architecture)
        self.toolchain = toolchain_instance.install()

    def build_firmware(self, _run_bin=None, _interrupt_flags=None):
        """
        Build firmware artifacts for the RH850 platform.

        Args:
            _run_bin (str | None): Unused runtime binary path.
            _interrupt_flags (dict | None): Unused interrupt-related settings.
        """
        self.build_toolchain()

    @staticmethod
    def lg_boot(session, run_bin, guests_bins=None, _hypervisor=None):
        """Power cycle the board, program the guests and the run image and reset into them."""
        images = []
        if guests_bins and os.path.isdir(guests_bins):
            images = [
                (os.path.join(guests_bins, name), None)
                for name in sorted(os.listdir(guests_bins))
                if name.endswith(".hex")
            ]
        images.append((run_bin, "0x0"))
        flash_boot(session, images)

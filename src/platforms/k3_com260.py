"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
Platform support for the SpacemiT K3 CoM260.
"""

# pylint: disable=duplicate-code
import importlib
import os
import shutil
import subprocess
import sys

CUR_DIR = os.path.dirname(os.path.abspath(__file__))

for _p in (
    os.path.abspath(os.path.join(CUR_DIR, "../toolchains")),
    os.path.abspath(os.path.join(CUR_DIR, "../")),
):
    if _p not in sys.path:
        sys.path.append(_p)

riscv64_unknown_elf = getattr(importlib.import_module("riscv64_unknown_elf"), "riscv64_unknown_elf")
generic_platform = getattr(importlib.import_module("generic_platform"), "generic_platform")
print_log = getattr(importlib.import_module("constants"), "print_log")
_cache = importlib.import_module("utils.cache")

TIMER_FREQ = 24_000_000  # Hz
CPU_FREQ = 2_400_000_000  # Hz

# what the board's boot ROM, FSBL and U-Boot need on the card, next to the payload
FIRMWARE = ("u-boot-env.bin", "bootinfo_block.bin", "FSBL.bin", "fw_dynamic.itb", "u-boot.itb", "boot.scr")
BOOTCMD = (
    "bootcmd=mmc dev 0; if part number mmc 0 bootfs bootpart && "
    "load mmc 0:${bootpart} 0x140000000 boot.scr; then source 0x140000000; else run autoboot; fi"
)


class k3_com260(generic_platform):  # pylint: disable=invalid-name,too-many-instance-attributes
    """Platform definition for the SpacemiT K3 CoM260: boots from an SD card."""

    def __init__(self, wrkdir):
        """
        Initialize platform paths, toolchain data, and firmware settings.

        Args:
            wrkdir (str): Framework working directory.
        """
        super().__init__(wrkdir)
        self.firmware_dir = f"{wrkdir}/platforms/firmware/k3-com260"
        self.srcs_dir = f"{wrkdir}/platforms/k3_com260"
        self.opensbi_repo = "https://github.com/spacemit-com/opensbi.git"
        self.uboot_repo = "https://github.com/spacemit-com/uboot-2022.10.git"
        # the tags, not the k3-br-v1.0.y branch, whose SPL outgrew the FSBL's size limit
        self.firmware_version = "k3-br-v1.0.0"
        # OpenSBI and U-Boot want a Linux toolchain, from PATH
        self.firmware_toolchain_prefix = "riscv64-unknown-linux-gnu-"
        self.toolchain = f"{wrkdir}/toolchains/riscv64-unknown-elf"
        self.toolchain_prefix = "riscv64-unknown-elf-"
        self.architecture = "riscv64"
        self.irq_flags = {}
        self.cpu_freq = CPU_FREQ
        self.timer_freq = TIMER_FREQ
        self.platform_name = "k3-com260"

        os.makedirs(self.firmware_dir, exist_ok=True)

    def setup_platform(self):  # pylint: disable=no-self-use
        """Perform any platform-specific setup steps."""
        return

    def build_toolchain(self):
        """Install the RISC-V bare-metal toolchain for the current host."""
        host_architecture = subprocess.check_output(["uname", "-m"], text=True).strip()
        self.toolchain = riscv64_unknown_elf(self.toolchain, host_architecture).install()

    def _run(self, command, cwd):
        print_log("INFO", f"Running command: {' '.join(command)}", tab_level=2)
        result = subprocess.run(
            command, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, check=False
        )
        if result.returncode != 0:
            raise RuntimeError(f"{' '.join(command)} failed:\n{result.stderr[-2000:]}")

    def _clone(self, repo, name):
        return _cache.SourceTree(os.path.join(self.srcs_dir, name), repo, self.firmware_version).ensure()

    def build_firmware(self, _run_bin=None, _interrupt_flags=None):
        """Build SpacemiT's OpenSBI and U-Boot and the environment that boots the card's script."""
        opensbi_tree = self._clone(self.opensbi_repo, "opensbi")
        uboot_tree = self._clone(self.uboot_repo, "u-boot")
        opensbi, uboot = opensbi_tree.path, uboot_tree.path
        scripts = [os.path.join(CUR_DIR, "k3_com260", name) for name in ("boot.cmd", "boot_scr.its")]
        step = _cache.Step(
            os.path.join(self.firmware_dir, ".build"),
            [
                opensbi_tree.state(), uboot_tree.state(), BOOTCMD,
                _cache.toolchain_id(self.firmware_toolchain_prefix),
                [_cache.file_digest(script) for script in scripts],
            ],
            [os.path.join(self.firmware_dir, name) for name in FIRMWARE],
        )
        if step.fresh():
            print_log("INFO", "K3 firmware is up to date.", tab_level=2)
            return
        step.stale()
        cross = f"CROSS_COMPILE={self.firmware_toolchain_prefix}"
        jobs = f"-j{os.cpu_count()}"

        self._run(["make", "PLATFORM=generic", "PLATFORM_DEFCONFIG=k3_defconfig", cross, jobs], opensbi)
        shutil.copy(os.path.join(opensbi, "build/platform/generic/firmware/fw_dynamic.itb"), self.firmware_dir)

        self._run(["make", "ARCH=riscv", cross, "k3_defconfig"], uboot)
        # where SPL stages each FIT before unpacking it: the vendor default,
        # 0x140000000, is where the payload is loaded
        self._run(["scripts/config", "--set-val", "SPL_LOAD_FIT_ADDRESS", "0x1f0000000"], uboot)
        self._run(["make", "ARCH=riscv", cross, "olddefconfig"], uboot)
        self._run(["make", "ARCH=riscv", cross, jobs], uboot)
        for name in ("u-boot.itb", "FSBL.bin", "bootinfo_block.bin"):
            shutil.copy(os.path.join(uboot, name), self.firmware_dir)

        # the vendor bootcmd never looks at the card's boot script
        with open(os.path.join(uboot, "u-boot-env-default.bin"), "rb") as stream:
            entries = stream.read()[4:].split(b"\0")
        lines = [
            entry.decode(errors="replace") for entry in entries
            if b"=" in entry and not entry.startswith((b"bootcmd=", b"bootdelay="))
        ]
        lines += [BOOTCMD, "bootdelay=3"]
        env_txt = os.path.join(self.firmware_dir, "u-boot-env.txt")
        with open(env_txt, "w", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")
        self._run(
            [os.path.join(uboot, "tools/mkenvimage"), "-s", "0x4000", "-p", "0xff",
             "-o", "u-boot-env.bin", env_txt],
            self.firmware_dir,
        )
        # this U-Boot takes a script only as a FIT
        for name in ("boot.cmd", "boot_scr.its"):
            shutil.copy(os.path.join(CUR_DIR, "k3_com260", name), self.firmware_dir)
        self._run([self._mkimage(), "-f", "boot_scr.its", "boot.scr"], self.firmware_dir)
        step.done()

    def _mkimage(self):
        built = os.path.join(self.srcs_dir, "u-boot", "tools", "mkimage")
        if os.path.isfile(built):
            return built
        if shutil.which("mkimage") is None:
            raise RuntimeError("mkimage not found: install u-boot-tools, or let kao build the firmware")
        return "mkimage"

    def lg_boot(self, session, run_bin, _guests_bins=None, _hypervisor=None):
        """Wrap run_bin in the FIT the card's boot script loads and boot the board from the card."""
        missing = [name for name in FIRMWARE if not os.path.isfile(os.path.join(self.firmware_dir, name))]
        if missing:
            raise FileNotFoundError(
                f"{', '.join(missing)} missing in {self.firmware_dir}; run without --no-firmware-build"
            )
        payload = os.path.join(self.firmware_dir, "payload")
        os.makedirs(payload, exist_ok=True)
        shutil.copy(run_bin, os.path.join(payload, "bao.bin"))
        shutil.copy(os.path.join(CUR_DIR, "k3_com260", "bao.its"), payload)
        self._run([self._mkimage(), "-f", "bao.its", "bao.itb"], payload)
        session.boot([(os.path.join(payload, "bao.itb"), None)], firmware=self.firmware_dir)

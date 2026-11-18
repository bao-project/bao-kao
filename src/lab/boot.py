"""
Copyright (c) Bao Project and Contributors. All rights reserved

SPDX-License-Identifier: Apache-2.0

Boot routines shared by lab boards.
"""

import os


def uboot_net_boot(session, run_bin, load_addr, timeout=120):
    """Fetch run_bin through U-Boot on the board's console and jump to it.

    The image is staged on the target's TFTP or HTTP provider, U-Boot loads
    it at load_addr and the console is left to the caller right after "go".
    """
    provider = session.provider()
    if provider is None:
        raise RuntimeError("the labgrid target has no TFTP or HTTP provider to stage the run image")
    # a local provider links the image by name and refuses an existing link
    stale = os.path.join(provider.provider.internal, os.path.basename(run_bin))
    if os.path.islink(stale):
        os.unlink(stale)
    path = provider.stage(run_bin)

    uboot = session.uboot()
    uboot.run_check("setenv autoload no")
    uboot.run_check("dhcp", timeout=timeout)
    serverip = session.option("serverip")
    if serverip:
        uboot.run_check(f"setenv serverip {serverip}")
    if path.startswith("http://") or path.startswith("https://"):
        if session.option("uboot_wget", "url") == "legacy":
            # U-Boot without lwIP takes "host:path", not a URL, and only port 80
            host, _, file_path = path.split("://", 1)[1].partition("/")
            path = f"{host.split(':')[0]}:/{file_path}"
        uboot.run_check(f"wget {load_addr} {path}", timeout=timeout)
    else:
        uboot.run_check(f"tftpboot {load_addr} {path}", timeout=timeout)
    session.console().sendline(f"go {load_addr}")
    # the next boot must wait for the prompt again
    session.target.deactivate(uboot)


def uboot_jtag_boot(session, run_bin, load_addr, firmware_dir):
    """Load the boot firmware and run_bin over JTAG and jump to run_bin.

    The loader driver leaves U-Boot starting with run_bin already in RAM at
    load_addr; the console is left to the caller right after "go".
    """
    # opened first, so U-Boot's banner is not lost while the loader runs
    session.console()
    session.loader().load([(run_bin, load_addr)], firmware=firmware_dir)
    uboot = session.uboot()
    session.console().sendline(f"go {load_addr}")
    session.target.deactivate(uboot)

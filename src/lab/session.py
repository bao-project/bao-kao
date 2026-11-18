"""
Copyright (c) Bao Project and Contributors. All rights reserved

SPDX-License-Identifier: Apache-2.0

labgrid session: the board access layer kao uses when run with --lg-env.

kao asks for drivers by protocol (power, console, U-Boot, file provider,
storage); whether the board is on this machine or behind an exporter is
decided by the environment file alone.
"""

import os

from constants import print_log  # pylint: disable=import-error

LAB_DIR = os.path.dirname(os.path.abspath(__file__))


class LabgridConsole:
    """Line reader over a labgrid ConsoleProtocol driver, for the kao logger."""

    def __init__(self, console, timeout=1.0):
        self._console = console
        self._timeout = timeout
        # bytes pexpect already pulled from the port while the boot driver
        # waited for its prompt
        expect = getattr(console, "_expect", None)
        self._buffer = bytes(getattr(expect, "buffer", b"") or b"")
        if expect is not None:
            expect.buffer = b""

    def readline(self):
        """Return one line, or b"" when nothing arrived within the timeout."""
        from pexpect import TIMEOUT  # pylint: disable=import-outside-toplevel

        while b"\n" not in self._buffer:
            try:
                self._buffer += self._console.read(size=1, timeout=self._timeout)
            except TIMEOUT:
                return b""
        line, _, self._buffer = self._buffer.partition(b"\n")
        return line + b"\n"

    def write(self, data):
        """Send bytes to the board."""
        self._console.write(data)

    def close(self):
        """The driver owns the connection; nothing to close here."""
        return


class LabgridSession:
    """One labgrid environment and target for the whole kao invocation."""

    def __init__(self, env_path, place=None):
        self.env_path = os.path.abspath(env_path)
        self.place = place
        self.env = None
        self.target = None
        self.flashed = False

    def open(self):
        """Load the environment and resolve the target."""
        os.environ.setdefault("LG_KAO_LAB", LAB_DIR)
        if self.place:
            os.environ["LG_PLACE"] = self.place
        try:
            from labgrid import Environment  # pylint: disable=import-outside-toplevel
        except ImportError as exc:
            raise RuntimeError(
                "labgrid is required for --lg-env (pip install labgrid)"
            ) from exc
        self.env = Environment(config_file=self.env_path)
        self.target = self.env.get_target()
        if self.target is None:
            raise RuntimeError(f"no 'main' target in {self.env_path}")
        print_log("INFO", f"labgrid target '{self.target.name}' from {self.env_path}", tab_level=1)

    def _driver(self, cls, **kwargs):
        return self.target.get_driver(cls, **kwargs)

    def power(self):
        """The board's power driver."""
        from labgrid.protocol import PowerProtocol  # pylint: disable=import-outside-toplevel
        return self._driver(PowerProtocol)

    def console(self):
        """The board's console driver."""
        from labgrid.protocol import ConsoleProtocol  # pylint: disable=import-outside-toplevel
        return self._driver(ConsoleProtocol)

    def console_reader(self):
        """The console wrapped for the kao logger."""
        return LabgridConsole(self.console())

    def uboot(self):
        """The U-Boot driver; activating it waits for the prompt."""
        return self._driver("UBootDriver")

    def provider(self):
        """The file provider the board can fetch from, or None."""
        from labgrid.exceptions import NoDriverFoundError  # pylint: disable=import-outside-toplevel
        for name in ("TFTPProviderDriver", "HTTPProviderDriver"):
            try:
                return self._driver(name)
            except NoDriverFoundError:
                continue
        return None

    def loader(self):
        """The driver that loads images into the board's RAM (JTAG, debugger), or None."""
        for driver in self.target.drivers:
            if callable(getattr(driver, "load", None)):
                return self._driver(driver.__class__)
        return None

    def has_storage(self):
        """Whether any driver can write an image to the board's boot medium."""
        return any(hasattr(driver, "write_image") for driver in self.target.drivers)

    def storage(self):
        """Any driver that can write an image to the board's boot medium."""
        for driver in self.target.drivers:
            if hasattr(driver, "write_image"):
                return self._driver(driver.__class__)
        raise RuntimeError("the labgrid target has no driver with write_image")

    def option(self, name, default=None):
        """A target option from the environment file."""
        return self.env.config.get_target_option(self.target.name, name, default)

    def flash(self, image):
        """Write the boot firmware to the board, powered off."""
        print_log("INFO", f"Flashing {os.path.basename(image)} through labgrid ...", tab_level=1)
        self.power().off()
        self.storage().write_image(image)
        self.flashed = True
        print_log("SUCCESS", "Board flashed.", tab_level=1)

    def power_off(self):
        """Power the board off, reporting instead of raising."""
        try:
            self.power().off()
        except Exception as exc:  # pylint: disable=broad-except
            print_log("WARNING", f"Power off failed: {exc}", tab_level=1)

    def close(self):
        """Power off and release everything the target holds."""
        if self.target is None:
            return
        self.power_off()
        self.target.cleanup()
        self.target = None

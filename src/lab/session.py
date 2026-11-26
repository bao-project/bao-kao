"""
Copyright (c) Bao Project and Contributors. All rights reserved

SPDX-License-Identifier: Apache-2.0

labgrid session: the board access layer kao uses when run with --lg-env.

kao asks for drivers by what they do (power, console, U-Boot, file provider,
storage, loader); whether the board is on this machine or behind an exporter is
decided by the environment file alone.
"""

import os
import shutil
import time
from importlib import metadata

from constants import print_log  # pylint: disable=import-error


# the oldest labgrid-bao-boards with every driver the environment files name
BAO_BOARDS_MIN = (0, 2, 0)
UPDATE_HINT = "run: pip install -U -r requirements.txt (in the kao directory)"


def check_bao_boards():
    """Refuse a labgrid-bao-boards older than the drivers kao needs."""
    try:
        installed = metadata.version("labgrid-bao-boards")
    except metadata.PackageNotFoundError:
        # on the Python path without pip, such as a checkout: nothing to compare
        return
    if tuple(int(part) for part in installed.split(".")[:3]) < BAO_BOARDS_MIN:
        wanted = ".".join(str(part) for part in BAO_BOARDS_MIN)
        raise RuntimeError(
            f"labgrid-bao-boards {installed} is older than the {wanted} kao needs; {UPDATE_HINT}"
        )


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

    def __init__(self, env_path, place=None, remote=None):
        """remote: None for the file as it is, or the acquire() arguments for a lab board."""
        self.env_path = os.path.abspath(env_path)
        self.place = place
        self.remote = remote
        self.acquired = None
        self.env = None
        self.target = None
        self.flashed = False

    def open(self):
        """Load the environment and resolve the target."""
        if self.remote is not None:
            from lab import remote  # pylint: disable=import-outside-toplevel
            self.acquired = remote.acquire(place=self.place, **self.remote)
            self.place = self.acquired
        if self.place:
            os.environ["LG_PLACE"] = self.place
        try:
            from labgrid import Environment  # pylint: disable=import-outside-toplevel
        except ImportError as exc:
            raise RuntimeError(f"physical boards need labgrid; {UPDATE_HINT}") from exc
        check_bao_boards()
        try:
            self.env = Environment(config_file=self.env_path)
        except ModuleNotFoundError as exc:
            raise RuntimeError(f"{self.env_path} imports {exc.name}; {UPDATE_HINT}") from exc
        self.target = self.env.get_target()
        if self.target is None:
            raise RuntimeError(f"no 'main' target in {self.env_path}")
        print_log("INFO", f"labgrid target '{self.target.name}' from {self.env_path}", tab_level=1)
        if not any(res.__class__.__name__ == "RemotePlace" for res in self.target.resources):
            self._check_tools()
            self._await_devices()

    def _check_tools(self):
        """Stop when a vendor tool the environment lists is not installed here."""
        for tool in self.option("tools", []):
            path = self.env.config.get_tool(tool)
            if shutil.which(path) is None:
                raise RuntimeError(
                    f"{tool} not found: install it and put it in PATH, "
                    f"or name its location under 'tools' in {self.env_path}"
                )

    def _await_devices(self):
        """Wait until every device of the board is connected, saying what is missing."""
        connect = self.option("connect", {})
        asked = set()
        while True:
            self.target.update_resources()
            missing = [res for res in self.target.resources if not getattr(res, "avail", True)]
            if not missing:
                break
            for res in missing:
                if res.name not in asked:
                    asked.add(res.name)
                    hint = connect.get(res.name, "connect it to this machine")
                    print_log("WARNING", f"Waiting for {res.name}: {hint}", tab_level=1)
            time.sleep(0.5)
        if asked:
            print_log("SUCCESS", "All devices found.", tab_level=1)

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
        """The driver that loads images into the board (JTAG, debugger, flash programmer), or None."""
        for driver in self.target.drivers:
            if callable(getattr(driver, "load", None)):
                return self._driver(driver.__class__)
        return None

    def stop_loader(self):
        """End the session a debugger loader keeps open after loading."""
        loader = self.loader()
        if loader is not None and callable(getattr(loader, "stop", None)):
            try:
                loader.stop()
            except Exception as exc:  # pylint: disable=broad-except
                print_log("WARNING", f"Stopping the loader failed: {exc}", tab_level=1)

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
        """Power off and release everything the target holds, the lab board included."""
        if self.target is not None:
            self.stop_loader()
            self.power_off()
            self.target.cleanup()
            self.target = None
        if self.acquired:
            from lab import remote  # pylint: disable=import-outside-toplevel
            remote.release(self.acquired)
            self.acquired = None

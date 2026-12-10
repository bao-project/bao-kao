"""
Copyright (c) Bao Project and Contributors. All rights reserved

SPDX-License-Identifier: Apache-2.0

labgrid session: the board access layer kao uses when run with --lg-env.

The environment file describes a kind of board: its drivers and the strategy
that boots it. Its devices are the ones on this machine, or those of a lab
board when one was reserved for the run.
"""

import logging
import os
import shutil
import tempfile
import time
from importlib import metadata

from constants import print_log  # pylint: disable=import-error


# the oldest bao-labgrid-boards with every driver and strategy the environment files name
BAO_BOARDS_MIN = (0, 5, 0)
UPDATE_HINT = "run: pip install -U -r requirements.txt (in the kao directory)"


def check_bao_boards():
    """Refuse a bao-labgrid-boards older than the drivers kao needs."""
    try:
        installed = metadata.version("bao-labgrid-boards")
    except metadata.PackageNotFoundError:
        # on the Python path without pip, such as a checkout: nothing to compare
        return
    if tuple(int(part) for part in installed.split(".")[:3]) < BAO_BOARDS_MIN:
        wanted = ".".join(str(part) for part in BAO_BOARDS_MIN)
        raise RuntimeError(
            f"bao-labgrid-boards {installed} is older than the {wanted} kao needs; {UPDATE_HINT}"
        )


def trace32_settings(tags):
    """A board's own TRACE32, from the tags the lab put on its place.

    A lab with several TRACE32 installations or debuggers tags each such
    board with t32_exe, t32_sys, t32_port and t32_node. Returns the
    Trace32Driver arguments and the tool paths they stand for.
    """
    driver, tools = {}, {}
    exe, system = tags.get("t32_exe"), tags.get("t32_sys")
    if exe:
        driver["executable"] = exe
    if system:
        driver["sys"] = system
    if tags.get("t32_port"):
        driver["port"] = int(tags["t32_port"])
    if tags.get("t32_node"):
        driver["node"] = tags["t32_node"]
    if exe and system:
        tools = {name: f"{system}/bin/pc_linux64/{name}" for name in (exe, "t32rem")}
    return driver, tools


def lab_environment(env_path, place, lab=None, tags=None):  # pylint: disable=too-many-locals
    """The environment file with a lab board in place of this machine's devices.

    Returns the path of a rewritten copy: the resources become the lab's
    place, a manual power switch becomes the lab's socket, and the tool
    paths and driver settings of this machine give way to the lab's own:
    those of its description (lab), then those of the board itself (tags,
    the place's). A file that names a place itself is left alone.
    """
    lab = lab or {}
    import yaml  # pylint: disable=import-outside-toplevel
    with open(env_path, encoding="utf-8") as stream:
        try:
            config = yaml.safe_load(stream)
        except yaml.constructor.ConstructorError:
            # labgrid's own tags, such as !template: written for a lab already
            return env_path
    target = config["targets"]["main"]
    if "RemotePlace" in (target.get("resources") or {}):
        return env_path
    target["resources"] = {"RemotePlace": {"name": place}}
    # in the same position: drivers are created in the file's order, a
    # strategy after what it binds
    drivers = target.get("drivers") or {}
    # a list when a driver appears twice, such as two consoles
    entries = drivers
    if not isinstance(drivers, list):
        entries = [{name: args} for name, args in drivers.items()]
    settings = dict(lab.get("drivers") or {})
    tools = dict(lab.get("tools") or {})
    trace32, trace32_tools = trace32_settings(tags or {})
    if trace32:
        settings["Trace32Driver"] = {**settings.get("Trace32Driver", {}), **trace32}
        tools.update(trace32_tools)
    rewritten = []
    for entry in entries:
        (name, args), = entry.items()
        if name == "ManualPowerDriver":
            name, args = "NetworkPowerDriver", {"delay": 3.0}
        rewritten.append({name: {**(args or {}), **settings.get(name, {})}})
    target["drivers"] = rewritten
    config.pop("tools", None)
    if tools:
        config["tools"] = tools
    with tempfile.NamedTemporaryFile(
        "w", prefix=f"kao-{place}-", suffix=".yaml", delete=False, encoding="utf-8"
    ) as copy:
        yaml.safe_dump(config, copy, sort_keys=False)
    return copy.name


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
        from pexpect import TIMEOUT  # pylint: disable=import-outside-toplevel,import-error

        while b"\n" not in self._buffer:
            try:
                # the driver's own read, not its public one: that one records a
                # labgrid step, and steps cannot overlap between the threads
                # that read a board's consoles
                self._buffer += self._console._read(size=1, timeout=self._timeout)  # pylint: disable=protected-access
            except TIMEOUT:
                return b""
        line, _, self._buffer = self._buffer.partition(b"\n")
        return line + b"\n"

    def write(self, data):
        """Send bytes to the board."""
        self._console._write(data)  # pylint: disable=protected-access

    @staticmethod
    def close():
        """The driver owns the connection; nothing to close here."""
        return


class LabgridSession:  # pylint: disable=too-many-instance-attributes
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
        self._copy = None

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
        # labgrid prints the progress of every upload to a lab when nothing
        # logs its subprocesses: give them a log that is listening, and quiet
        process_log = logging.getLogger("Process")
        process_log.setLevel(logging.INFO)
        process_log.addHandler(logging.NullHandler())
        process_log.propagate = False
        env_path = self.env_path
        if self.acquired:
            from lab import remote  # pylint: disable=import-outside-toplevel
            env_path = lab_environment(
                self.env_path, self.acquired, remote.lab_config(), remote.tags(self.acquired)
            )
            self._copy = env_path if env_path != self.env_path else None
        try:
            self.env = Environment(config_file=env_path)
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
        # pylint: disable-next=import-outside-toplevel,import-error
        from labgrid.protocol import PowerProtocol
        return self._driver(PowerProtocol)

    def consoles(self):
        """The board's console drivers, opened."""
        # pylint: disable-next=import-outside-toplevel,import-error
        from labgrid.protocol import ConsoleProtocol
        found = [driver for driver in self.target.drivers if isinstance(driver, ConsoleProtocol)]
        for driver in found:
            self.target.activate(driver)
        return found

    def console_readers(self):
        """Every console of the board wrapped for the kao logger."""
        return [LabgridConsole(console) for console in self.consoles()]

    def boot(self, images, firmware=None):
        """Power cycle the board and start the images, the way its strategy knows."""
        # all of them before the board starts: a guest may print on another
        # port than the hypervisor
        self.consoles()
        self.target.get_strategy().boot(images, firmware=firmware)

    def off(self):
        """Power the board off and end what the boot left open, reporting instead of raising."""
        try:
            self.target.get_strategy().off()
        except Exception as exc:  # pylint: disable=broad-except
            print_log("WARNING", f"Powering the board off failed: {exc}", tab_level=1)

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

    def close(self):
        """Power off and release everything the target holds, the lab board included."""
        if self.target is not None:
            self.off()
            self.target.cleanup()
            self.target = None
        if self._copy:
            os.unlink(self._copy)
            self._copy = None
        if self.acquired:
            from lab import remote  # pylint: disable=import-outside-toplevel
            remote.release(self.acquired)
            self.acquired = None

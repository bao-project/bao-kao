"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
Generic platform and emulator helpers used by the Bao Kao Framework.
"""

# pylint: disable=duplicate-code
import os
# pylint: disable=duplicate-code
import socket
# pylint: disable=duplicate-code
import subprocess
# pylint: disable=duplicate-code
import sys
# pylint: disable=duplicate-code
import time

CUR_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.abspath(os.path.join(CUR_DIR, "../")) not in sys.path:
    sys.path.append(os.path.abspath(os.path.join(CUR_DIR, "../")))

# pylint: disable=duplicate-code
from constants import print_log  # pylint: disable=wrong-import-position

# Telnet protocol bytes (RFC 854): the FVP terminals speak telnet.
TELNET_IAC = 255
TELNET_SB = 250
TELNET_SE = 240
TELNET_WILL, TELNET_WONT, TELNET_DO, TELNET_DONT = 251, 252, 253, 254


class FvpTerminalPort:
    """
    Small serial-like wrapper for FVP terminal TCP endpoints.

    Exposes .readline(), .write(), .close(), and .name so the logger can
    treat it like a serial port.
    """

    def __init__(self, host, port, timeout=1):
        """
        Initialize a TCP-backed terminal endpoint.

        Args:
            host (str): Remote host name or IP address.
            port (int): TCP port number.
            timeout (int | float): Read timeout in seconds.
        """
        self.host = host
        self.port = int(port)
        self.timeout = timeout
        self.name = f"tcp://{host}:{port}"
        self.sock = socket.create_connection((host, int(port)), timeout)
        self.received = b""
        self.unparsed = b""

    def _strip_telnet(self, data):  # pylint: disable=too-many-branches
        """
        Take the telnet commands out of received bytes, refusing every option
        the other side offers or asks for.

        A command cut short by the end of the data is kept for the next call.
        """
        data = self.unparsed + data
        text = bytearray()
        i = 0
        while i < len(data):
            if data[i] != TELNET_IAC:
                if data[i] not in (0x00, 0x11):
                    text.append(data[i])
                i += 1
                continue
            if i + 1 >= len(data):
                break
            command = data[i + 1]
            if command == TELNET_IAC:
                text.append(TELNET_IAC)
                i += 2
            elif command == TELNET_SB:
                end = i + 2
                while True:
                    end = data.find(bytes([TELNET_IAC]), end)
                    if end < 0 or end + 1 >= len(data):
                        end = -1
                        break
                    if data[end + 1] == TELNET_SE:
                        break
                    end += 2

                if end < 0:
                    break
                i = end + 2
            elif command in (TELNET_WILL, TELNET_WONT, TELNET_DO, TELNET_DONT):
                if i + 2 >= len(data):
                    break
                refusal = TELNET_DONT if command in (TELNET_WILL, TELNET_WONT) else TELNET_WONT
                self.sock.sendall(bytes([TELNET_IAC, refusal, data[i + 2]]))
                i += 3
            else:
                i += 2
        self.unparsed = data[i:]
        return bytes(text)

    def readline(self):
        """
        Read one line from the terminal connection.

        Returns:
            bytes: Received line data, or an empty byte string on timeout/EOF.
        """
        deadline = time.monotonic() + self.timeout
        while b"\n" not in self.received:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self.sock.settimeout(remaining)
            try:
                data = self.sock.recv(4096)
            except socket.timeout:
                break
            if not data:
                break
            self.received += self._strip_telnet(data)
        line, newline, self.received = self.received.partition(b"\n")
        return line + newline

    def write(self, data):
        """
        Write raw data to the terminal connection.

        Args:
            data (bytes): Data to send.
        """
        self.sock.sendall(data.replace(bytes([TELNET_IAC]), bytes([TELNET_IAC, TELNET_IAC])))

    def close(self):
        """Close the terminal connection."""
        self.sock.close()


def guest_elfs(guests_bins):
    """The guest ELF files of a build directory, in a stable order."""
    if not guests_bins or not os.path.isdir(guests_bins):
        return []
    return sorted(
        os.path.join(guests_bins, name)
        for name in os.listdir(guests_bins)
        if name.endswith(".elf")
    )


def fvp_terminal_args():
    """
    Model arguments that give each terminal of an FVP its own port, 5000 plus
    its number: left to itself the model hands out the ports from 5000 in the
    order its terminals happen to start.
    """
    args = []
    for terminal in range(4):
        args.extend(["-C", f"bp.terminal_{terminal}.start_port={5000 + terminal}"])
    return args


class generic_platform:  # pylint: disable=invalid-name,too-few-public-methods
    """Base platform abstraction shared by real boards and emulators."""

    def __init__(self, wrkdir):  # pylint: disable=unused-argument
        """
        Initialize common platform state.

        Args:
            wrkdir (str): Framework working directory.
        """
        self.is_emulated = False
        # how long a lab run may take from power-on to the end-of-test marker
        self.boot_timeout = 180

    @staticmethod
    def run_command(command, log_tab_level=0, cwd=None):
        """
        Launch a subprocess and return the process handle.

        Args:
            command (list[str]): Command and arguments to execute.
            log_tab_level (int): Indentation level for logging output.
            cwd (str | None): Optional working directory.

        Returns:
            subprocess.Popen: Spawned process handle.
        """
        print_log(
            "[INFO]",
            f"Running command: {' '.join(command)}",
            tab_level=log_tab_level,
        )
        proc = subprocess.Popen(  # pylint: disable=consider-using-with
            command,
            cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        return proc


class generic_emulator(generic_platform):  # pylint: disable=invalid-name
    """Base emulator helper with port and pseudo-terminal utilities."""

    def __init__(self, wrkdir):
        """
        Initialize emulator-specific state.

        Args:
            wrkdir (str): Framework working directory.
        """
        super().__init__(wrkdir)
        self.is_emulated = True
        self.boot_timeout = 60

    @staticmethod
    def check_port_in_use(host, port):
        """
        Check whether a TCP port is currently in use.

        Args:
            host (str): Host name or IP address.
            port (int): TCP port number.

        Returns:
            bool: True if the port is open, otherwise False.
        """
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            return sock.connect_ex((host, port)) == 0

    @staticmethod
    def scan_pts_ports():
        """
        Scan available pseudo-terminal ports.

        Returns:
            list[str]: Available `/dev/pts` entries.
        """
        result = subprocess.run(
            ["ls", "/dev/pts/"],
            stdout=subprocess.PIPE,
            check=True,
        )
        return result.stdout.decode("ascii").split()

    @staticmethod
    def diff_ports(ports_init, ports_end):
        """
        Find pseudo-terminal ports allocated between two snapshots.

        Args:
            ports_init (list[str]): Initial port list.
            ports_end (list[str]): Final port list.

        Returns:
            list[str]: Ports present only in the final snapshot.
        """
        return list(set(ports_end) - set(ports_init))

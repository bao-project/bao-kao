#!/usr/bin/env python3
"""
Copyright (c) Bao Project and Contributors. All rights reserved

SPDX-License-Identifier: Apache-2.0

Fake board: a QEMU instance that behaves like a board in a lab.

The console is a TCP port that stays up across power cycles, power and the
flash image are driven over HTTP, and the board reaches a TFTP directory
through QEMU user networking (host address 10.0.2.2). labgrid sees it as a
NetworkSerialPort, an HttpDigitalOutput, a FakeBoardStorage and a
TFTPProvider; nothing in the client knows it is not real hardware.
"""

import argparse
import json
import os
import select
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _listen(bind, port):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((bind, port))
    srv.listen(5)
    return srv


class ConsoleRelay(threading.Thread):
    """Bridge the QEMU serial socket to any number of console clients."""

    def __init__(self, bind, console_port, qemu_port):
        super().__init__(daemon=True)
        self.console_srv = _listen(bind, console_port)
        self.qemu_srv = _listen("127.0.0.1", qemu_port)
        self.qemu_conn = None
        self.clients = []

    def run(self):
        while True:
            watched = [self.console_srv, self.qemu_srv, *self.clients]
            if self.qemu_conn is not None:
                watched.append(self.qemu_conn)
            ready, _, _ = select.select(watched, [], [], 1.0)
            for sock in ready:
                if sock is self.console_srv:
                    conn, _ = sock.accept()
                    self.clients.append(conn)
                elif sock is self.qemu_srv:
                    conn, _ = sock.accept()
                    if self.qemu_conn is not None:
                        self.qemu_conn.close()
                    self.qemu_conn = conn
                elif sock is self.qemu_conn:
                    self._from_board(sock)
                else:
                    self._from_client(sock)

    def _from_board(self, sock):
        data = sock.recv(4096)
        if not data:
            sock.close()
            self.qemu_conn = None
            return
        for client in list(self.clients):
            try:
                client.sendall(data)
            except OSError:
                self._drop(client)

    def _from_client(self, sock):
        try:
            data = sock.recv(4096)
        except OSError:
            data = b""
        if not data:
            self._drop(sock)
            return
        if self.qemu_conn is not None:
            try:
                self.qemu_conn.sendall(data)
            except OSError:
                pass

    def _drop(self, client):
        client.close()
        self.clients.remove(client)


class Board:
    """One QEMU instance with a flash image and a power state."""

    def __init__(self, args):
        self.state_dir = os.path.abspath(args.state_dir)
        self.flash = os.path.join(self.state_dir, "flash.bin")
        self.tftp_dir = os.path.join(self.state_dir, "tftp")
        self.log_path = os.path.join(self.state_dir, "qemu.log")
        os.makedirs(self.tftp_dir, exist_ok=True)
        self.args = args
        self.proc = None
        self.lock = threading.Lock()

    def command(self):
        """The QEMU command line for this board."""
        return [
            self.args.qemu,
            "-display", "none", "-monitor", "none",
            "-M", f"virt,secure=on,virtualization=on,gic-version={self.args.gic}",
            "-cpu", "cortex-a53,pmu=on",
            "-smp", str(self.args.cpus),
            "-m", self.args.memory,
            "-bios", self.flash,
            "-device", "virtio-net-device,netdev=net0",
            "-netdev", f"user,id=net0,tftp={self.tftp_dir}",
            "-serial", f"tcp:127.0.0.1:{self.args.qemu_port}",
        ]

    def is_on(self):
        """Whether QEMU is running."""
        return self.proc is not None and self.proc.poll() is None

    def on(self):
        """Start QEMU from the flash image."""
        with self.lock:
            if self.is_on():
                return
            if not os.path.isfile(self.flash):
                raise FileNotFoundError(f"no flash image at {self.flash}, flash the board first")
            with open(self.log_path, "ab") as log:
                self.proc = subprocess.Popen(  # pylint: disable=consider-using-with
                    self.command(),
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            print(f"[fakeboard] power on (pid {self.proc.pid})", flush=True)

    def off(self):
        """Stop QEMU."""
        with self.lock:
            if self.proc is None:
                return
            if self.proc.poll() is None:
                os.killpg(self.proc.pid, signal.SIGTERM)
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                    self.proc.wait()
            self.proc = None
            print("[fakeboard] power off", flush=True)

    def write_flash(self, data):
        """Replace the flash image; only allowed while off."""
        with self.lock:
            if self.is_on():
                raise RuntimeError("cannot write the flash while the board is on")
            tmp = self.flash + ".tmp"
            with open(tmp, "wb") as out:
                out.write(data)
            os.replace(tmp, self.flash)
            print(f"[fakeboard] flash written ({len(data)} bytes)", flush=True)

    def write_tftp(self, name, data):
        """Drop a file into the TFTP directory the board fetches from."""
        name = os.path.basename(name)
        with open(os.path.join(self.tftp_dir, name), "wb") as out:
            out.write(data)
        print(f"[fakeboard] tftp file {name} written ({len(data)} bytes)", flush=True)


class ControlHandler(BaseHTTPRequestHandler):
    """HTTP control: /power (GET, PUT "1"/"0"), /flash (PUT), /tftp/<name> (PUT), /state."""

    board = None

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        return

    def _reply(self, code, body, ctype="text/plain"):
        """Send a complete response."""
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        """The request body."""
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length)

    def do_GET(self):  # pylint: disable=invalid-name
        """Report power state or the whole board state."""
        if self.path == "/power":
            self._reply(200, "1" if self.board.is_on() else "0")
        elif self.path == "/state":
            state = {
                "power": self.board.is_on(),
                "flash": os.path.isfile(self.board.flash),
                "tftp": sorted(os.listdir(self.board.tftp_dir)),
            }
            self._reply(200, json.dumps(state), "application/json")
        else:
            self._reply(404, "not found")

    def do_PUT(self):  # pylint: disable=invalid-name
        """Switch power, write the flash or add a TFTP file."""
        body = self._body()
        try:
            if self.path == "/power":
                value = body.strip().lower()
                if value in (b"1", b"on", b"true"):
                    self.board.on()
                elif value in (b"0", b"off", b"false"):
                    self.board.off()
                else:
                    self._reply(400, "power body must be 1 or 0")
                    return
                self._reply(200, "1" if self.board.is_on() else "0")
            elif self.path == "/flash":
                self.board.write_flash(body)
                self._reply(200, "ok")
            elif self.path.startswith("/tftp/"):
                self.board.write_tftp(self.path[len("/tftp/"):], body)
                self._reply(200, "ok")
            else:
                self._reply(404, "not found")
        except (RuntimeError, FileNotFoundError) as exc:
            self._reply(409, str(exc))

    do_POST = do_PUT


def parse_args(argv):
    """Command line options."""
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--state-dir", default="/tmp/kao-fakeboard",
                        help="flash image, TFTP directory and QEMU log (default: %(default)s)")
    parser.add_argument("--bind", default="127.0.0.1",
                        help="address for the console and control ports (default: %(default)s)")
    parser.add_argument("--console-port", type=int, default=5001)
    parser.add_argument("--control-port", type=int, default=5002)
    parser.add_argument("--qemu-port", type=int, default=5003,
                        help="loopback port QEMU connects its serial to")
    parser.add_argument("--qemu", default="qemu-system-aarch64")
    parser.add_argument("--gic", default="3")
    parser.add_argument("--cpus", type=int, default=4)
    parser.add_argument("--memory", default="4G")
    return parser.parse_args(argv)


def main(argv=None):
    """Serve one fake board until interrupted."""
    args = parse_args(argv)
    board = Board(args)
    relay = ConsoleRelay(args.bind, args.console_port, args.qemu_port)
    relay.start()
    ControlHandler.board = board
    server = ThreadingHTTPServer((args.bind, args.control_port), ControlHandler)
    print(
        f"[fakeboard] state {board.state_dir}, console {args.bind}:{args.console_port}, "
        f"control http://{args.bind}:{args.control_port}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        board.off()
        time.sleep(0.1)


if __name__ == "__main__":
    sys.exit(main())

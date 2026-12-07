"""
Copyright (c) Bao Project and Contributors. All rights reserved

SPDX-License-Identifier: Apache-2.0

Boards in a labgrid lab: where the lab is, which of its boards fit a
platform, and reserving one for the run.

The lab is described once per machine in ~/.config/kao/lab.yaml
($KAO_LAB_CONFIG names another file):

    coordinator: localhost:20408   # the lab's coordinator, as seen from the ssh host
    proxy: lab                     # the ssh host everything is reached through
    tries: 10                      # how often to try when every board is taken
    wait: 30                       # seconds between tries
    user: jane                     # the account on the ssh host, asked from it by default
    host: lab                      # that machine's own name, asked from it by default
    tools:                         # vendor tools the lab does not have in its PATH
      t32marm: /opt/t32/bin/pc_linux64/t32marm
    drivers:                       # driver settings that differ in the lab
      Trace32Driver:
        sys: /opt/t32

A board's own tags t32_exe, t32_sys, t32_port and t32_node come before
these: a lab with more than one TRACE32 says per board which one it is.

A board is held as <host>/<user>, the same holder as when it is reserved
from a shell on the lab itself.
"""

import os
import subprocess
import sys
import time

import yaml

from constants import print_log  # pylint: disable=import-error

CONFIG = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "kao", "lab.yaml"
)
TRIES = 10
WAIT = 30


def lab_config():
    """The lab described on this machine, in the file or in labgrid's own variables."""
    path = os.environ.get("KAO_LAB_CONFIG", CONFIG)
    config = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as stream:
            config = yaml.safe_load(stream) or {}
    config.setdefault("coordinator", os.environ.get("LG_COORDINATOR"))
    config.setdefault("proxy", os.environ.get("LG_PROXY"))
    if not config["coordinator"]:
        raise RuntimeError(
            f"no lab known on this machine: describe it in {path} "
            "(coordinator, proxy; see docs/lab.md in kao)"
        )
    return config


def connect(config):
    """Point labgrid at the lab; to be called before labgrid opens anything."""
    os.environ["LG_COORDINATOR"] = str(config["coordinator"])
    if config.get("proxy"):
        os.environ["LG_PROXY"] = str(config["proxy"])
        # pylint: disable-next=import-outside-toplevel,import-error
        from labgrid.util.proxy import proxymanager
        proxymanager.force_proxy(str(config["proxy"]))
        user, host = identity(config)
        os.environ.setdefault("LG_USERNAME", user)
        os.environ.setdefault("LG_HOSTNAME", host)


def identity(config):
    """The account and machine name kao has on the lab's ssh host."""
    user, host = config.get("user"), config.get("host")
    if not (user and host):
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", str(config["proxy"]), "id -un; hostname"],
            capture_output=True, text=True, check=False,
        )
        answer = result.stdout.split()
        if result.returncode != 0 or len(answer) != 2:
            reason = (result.stderr.strip().splitlines() or ["no answer"])[-1]
            raise RuntimeError(f"cannot log in to the lab at {config['proxy']}: {reason}")
        user, host = user or answer[0], host or answer[1]
    return str(user), str(host)


LIST_PLACES = """
import sys
from labgrid.remote.client import start_session
session = start_session(sys.argv[1], extra={})
for name, place in sorted(session.places.items()):
    print(name, place.tags.get("board", ""))
"""


def boards(platforms):
    """The lab's places tagged board=<platform>, by name."""
    # in a process of its own: the client session would otherwise stay
    # between kao and the one labgrid opens for the board
    result = subprocess.run(
        [sys.executable, "-c", LIST_PLACES, os.environ["LG_COORDINATOR"]],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        reason = (result.stderr.strip().splitlines() or ["no answer"])[-1]
        raise RuntimeError(f"cannot reach the lab: {reason}")
    places = [line.split() for line in result.stdout.splitlines()]
    return [place[0] for place in places if len(place) == 2 and place[1] in platforms]


PLACE_TAGS = """
import sys
from labgrid.remote.client import start_session
session = start_session(sys.argv[1], extra={})
for key, value in sorted(session.places[sys.argv[2]].tags.items()):
    print(key, value)
"""


def tags(place):
    """The tags of a place, such as the lab's settings for that one board."""
    result = subprocess.run(
        [sys.executable, "-c", PLACE_TAGS, os.environ["LG_COORDINATOR"], place],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        reason = (result.stderr.strip().splitlines() or ["no answer"])[-1]
        raise RuntimeError(f"cannot read the tags of {place}: {reason}")
    pairs = (line.split(None, 1) for line in result.stdout.splitlines())
    return {pair[0]: pair[1] for pair in pairs if len(pair) == 2}


def _client(place, command):
    return subprocess.run(
        [sys.executable, "-m", "labgrid.remote.client", "-p", place, command],
        capture_output=True, text=True, check=False,
    )


def acquire(platforms, place=None, tries=None, wait=None):
    """Reserve a board of the platform and return its place name.

    Every fitting board is tried in turn; when all are taken the round is
    repeated after a wait, and the last refusal is reported once the tries
    are used up. A place given by name is the only candidate.
    """
    config = lab_config()
    connect(config)
    tries = int(tries or config.get("tries", TRIES))
    wait = float(wait if wait is not None else config.get("wait", WAIT))
    candidates = [place] if place else boards(platforms)
    if not candidates:
        raise RuntimeError(f"the lab has no board tagged board={platforms[0]}")
    refusal = ""
    for attempt in range(1, tries + 1):
        for name in candidates:
            result = _client(name, "acquire")
            if result.returncode == 0:
                print_log("INFO", f"Acquired {name}.", tab_level=0)
                return name
            refusal = (result.stderr or result.stdout).strip().splitlines()[-1:]
            refusal = refusal[0] if refusal else "acquire failed"
        if attempt < tries:
            print_log(
                "WARNING",
                f"No free board among {', '.join(candidates)} ({refusal}); "
                f"try {attempt} of {tries}, next in {wait:g} s",
                tab_level=1,
            )
            time.sleep(wait)
    raise RuntimeError(
        f"no free board among {', '.join(candidates)} after {tries} tries: {refusal}"
    )


def release(place):
    """Give the board back, reporting instead of raising."""
    result = _client(place, "release")
    if result.returncode == 0:
        print_log("INFO", f"Released {place}.", tab_level=0)
    else:
        print_log("WARNING", f"Releasing {place} failed: {result.stderr.strip()}", tab_level=1)

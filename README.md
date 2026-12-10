# Bao Kao

Bao Kao (kao) builds, deploys and runs test guests on top of the Bao hypervisor
for a target platform, and reports the results printed by the tests over the
platform serial port.

It runs on emulators (QEMU, Arm FVP) and on physical boards, on your desk or
in a remote lab, with the same command.

## Quick start

From the project under test, here bao-hypervisor with kao at `tests/kao`:

```sh
make tests PLATFORM=qemu-aarch64-virt              # an emulator, launched by kao
make tests PLATFORM=zcu104                         # the board plugged into this machine
make tests PLATFORM=zcu104 KAO_REMOTE=y            # a free board of that kind in a lab
```

kao installs the toolchain and builds the firmware, the guests and the
hypervisor, runs the tests and prints one line per test and a total.
Physical boards go through [labgrid](https://labgrid.readthedocs.io/) and
need `pip install -r requirements.txt`.

With a board on the desk:

1. `pip install -r tests/kao/requirements.txt`, and open
   `src/lab/envs/<platform>.yaml`: its first lines say what to connect,
   which switches to set and which vendor tool has to be in `PATH`.
2. `make tests PLATFORM=<platform>`.
3. kao stops at once if the vendor tool is missing, and names any cable
   that is not plugged in and waits for it.
4. It builds the guests and Bao, then asks you to power cycle the board
   (press Enter when done), since the shipped files have no switchable
   socket.
5. It loads the images, follows the console and prints one line per test
   and a total. It asks once more, to switch the board off.

With a board in a lab:

1. Once: an account on the lab reachable by ssh without a password, and
   the lab's address in `~/.config/kao/lab.yaml`.
2. `make tests PLATFORM=<platform> KAO_REMOTE=y`.
3. kao prints the board it reserved (`Acquired zcu104-1.`), builds, then
   `Booting zcu104-1 and running the tests ...`, the same test lines and
   total, and `Released zcu104-1.` Nobody is asked anything: power is the
   lab's socket, and the vendor tools are the lab's.

## Documentation

| # | Document | What it covers |
|---|---|---|
| 1 | [docs/tests.md](docs/tests.md) | the layout kao expects, writing tests, IDs, tags, environments |
| 2 | [docs/running.md](docs/running.md) | selecting tests, the options, driving kao from a project's build system |
| 3 | [docs/boards.md](docs/boards.md) | physical boards: the environment files, each way of booting a board, the labgrid dependency |
| 4 | [docs/lab.md](docs/lab.md) | boards in a labgrid lab: setup, reservation, what the lab must provide |

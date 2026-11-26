# Bao Kao

Bao Kao (kao) builds, deploys and runs test guests on top of the Bao hypervisor
for a target platform, and reports the results printed by the tests over the
platform serial port.

## Layout expected by kao

kao lives in the `tests/kao` directory of the project under test and, by
default, expects the tests next to it:

```
 project
 ├── src
 ├── tests
 │   ├── kao                       (this repository, git submodule)
 │   ├── tests
 │   │   ├── src                   (test sources, any layout)
 │   │   │   ├── boot.c
 │   │   │   └── irq.c
 │   │   └── envs
 │   │       ├── baremetal         (one directory per environment)
 │   │       │   ├── qemu-aarch64-virt.yaml
 │   │       │   └── zcu104.yaml
 │   │       └── dual
 │   │           └── qemu-aarch64-virt.yaml
 │   └── tests.mk
```

The project decides how `src` is organized and which parts apply to a build.
Without further options kao considers the whole `src` tree. With `--tests-src`
(repeatable, a directory scanned non-recursively or a single file, always
under `src`) the project hands kao exactly the sources for the current
platform. `--tests-root` and `--envs` override the default locations. Tests
run in the order the sources are given.

An environment is a Bao configuration (the VMs, their images and platform
resources) described in YAML. An environment is available for a platform when
`tests/envs/<env>/<platform>.yaml` (or `<env>/<platform>/<platform>.yaml`)
exists. kao renders the YAML into the Bao `config.c` at build time.

## Writing tests

A test is an ordinary C function registered with `KAO_TEST`:

```c
#include "kao.h"

static void timer_irq(void)
{
    ...
    EXPECTED_TRUE(irq_en_timer);
}
KAO_TEST(00_00_01_00, timer_irq, TAGS(irq, timer), ENVS(baremetal), "Timer interrupt is handled");
```

The macro arguments are:

1. The ID: a token of letters, digits and underscores (`101`, `00_00_01_00`,
   `boot_smp`). kao does not interpret it; the project defines its own scheme
   and is responsible for assigning IDs. kao only refuses duplicates.
2. The function that runs the test: `static void fn(void)`. The registration
   line redeclares it, so a non-static function or another signature is a
   compile error. Tests that are not selected for a run are left out of the
   guest binary.
3. The tags, `TAGS(a, b, ...)` or a `"a, b"` string. A test can have no tags.
4. The environments the test can run in, `ENVS(a, b, ...)` or a string. At
   least one is required.
5. A description string.

Tags shared by every test in a file can be declared once, optionally, anywhere
at file scope:

```c
FILE_TAGS(arch, armv8);
```

Each test in that file then carries those tags in addition to its own. Tags
are matched case-insensitively; kao lower-cases them at discovery and on the
command line. What tags mean, and which ones a project requires, is the
project's convention; kao only matches them.

Assertions (`EXPECTED_EQUAL`, `EXPECTED_TRUE`, `KAO_FAIL`, ...) are declared in
`kao_assert.h`, and `kao_commands.h` provides the commands understood by kao
(`COMMAND_SET_TIMEOUT`, `COMMAND_SEND_CHAR`, ...). Every CPU of the guest runs
the test function; only failures recorded on the master CPU count.

kao owns the test framework under `src/kao/`: the harness `kao.c` and the
headers in `inc/`, shared by every guest, and one folder per supported guest
under `guests/` with the hook that guest's build system expects. For
[bao-baremetal-test](https://github.com/bao-project/bao-baremetal-test) that
is `guests/baremetal/src/bao-test.mk`, which its `setup.mk` includes through
`TESTF_TESTS_DIR`. Nothing is copied: kao builds a pinned checkout of the guest
with `TESTF_TESTS_DIR` pointing at that folder, the project's test sources are
included from where they live, and only the two files kao generates go to the
work directory (`KAO_GEN_DIR`).

Discovery is done by the C preprocessor: kao writes `kao_all.c`, which
includes every candidate source, and the guest's `kao-discover` target
preprocesses it with `KAO_DISCOVERY` defined, where `KAO_TEST` expands to one
marker line per test. For every environment kao then generates `kao_tests.c`,
a single file that includes the sources holding selected tests and ends with
the table the harness iterates. Descriptors and test functions are static, so
the compiler drops whatever that table does not reference. Because the
selected sources are compiled as one unit, static names and file-level macros
must be unique across test files.

Other guests follow the same shape: a folder under `guests/` with whatever
that build system needs (a `sources.mk`, a `CMakeLists.txt`, a Makefile) to
compile `kao.c` and `kao_tests.c` and to run the discovery preprocess,
plus a small port of the harness entry and `cpu_is_master`.

## Running

From the project under test:

```sh
make tests PLATFORM=qemu-aarch64-virt
```

or directly:

```sh
python3 tests/kao/src/kao.py -p qemu-aarch64-virt --hyp-srcs . -t
```

Selecting tests:

```sh
-t                       # all tests
-t 00_00_01_00,00_00_01_01   # by ID, exactly as registered
-x 00_00_01_01           # exclude IDs
--tags irq,timer         # tests carrying all of the listed tags
--exclude-tags slow      # drop tests carrying any of the listed tags
--env baremetal    # only these environments
--generate-id-readme   # print the discovered tests and exit (needs the toolchain)
```

A selected test runs once in every environment it declares that the platform
provides, unless `--env` narrows the list. Tests whose environments are all
unavailable for the platform are skipped with a warning.

Other useful options: `-l` (verbosity of kao and of the tests: 0 the test
results only, 1 one line per test with failure details and kao's main steps,
2 everything), `-e` (serial echo
filtering: `tf` shows the test output, `full` the whole serial log including
the `[KAO-C]` protocol lines),
`--tests-root`, `--tests-src`, `--envs`, `--plat-virt-args`,
`--no-firmware-build`, `--no-toolchain-build`, `--wrkdir`.
Run with `-h` for the full list.

## Boards through labgrid

Emulated platforms (QEMU, FVP) run on this machine and kao launches them
itself. Physical boards are always driven through
[labgrid](https://labgrid.readthedocs.io/), which is the board access layer:
reservation, power, console, loading and image transport come from an
environment file, and kao only asks for drivers. The same file shape
describes a board on the desk or one behind a labgrid exporter in a lab, so
kao never knows the difference.

```sh
pip install -r tests/kao/requirements.txt
make tests PLATFORM=zcu104                              # the board plugged into this machine
LG_ENV=~/lab/zcu104.yaml make tests PLATFORM=zcu104     # your own environment file
python3 tests/kao/src/kao.py -p zcu104 --lg-env ~/lab/zcu104.yaml ...
```

Without an environment file kao takes the one it ships for the platform,
`src/lab/envs/<platform>.yaml`. Those files need no editing for one board
plugged into this machine: they match the board's USB devices by type, not
by serial number, and use `ManualPowerDriver`, so kao asks you to power
cycle the board when it needs to. Each file starts with what to connect
and where, and the software it needs. Before a run kao checks both: it
stops if a vendor tool the file lists (`xsdb`, TRACE32, `rfp-cli`) is not
installed, and it names any device that is not connected (the console
cable, the debugger) and waits until it appears. Copy one and edit the copy to add a power
socket, or serial numbers once two boards of a kind share the machine.

Options: `--remote` (or `$KAO_REMOTE`) runs on a board in a lab, see below;
`--lg-env` (or `$LG_ENV`) selects another environment file; `--lg-place` (or `$LG_PLACE`) names the place for
a remote environment; `--flash` writes the boot firmware before running. The
firmware is also flashed whenever kao built it in the same invocation.

What kao expects from the target: a console driver and a boot strategy from
labgrid-bao-boards, which binds the power driver and whatever loads the
board. A platform hands the strategy its images and reads the console; how
they reach the board (power cycle, firmware, JTAG, debugger, U-Boot
commands) is the strategy's business, the same on the desk and in a lab.

| # | Platform | Boot | Strategy, loader driver | Environment file |
|---|---|---|---|---|
| 1 | `zcu104` | JTAG, nothing on the board | `UBootLoaderStrategy`, `ZynqMPJTAGBootDriver` (`xsdb`) | `zcu104.yaml` |
| 2 | `zcu104` | U-Boot fetches the image over the network | `UBootNetStrategy`, a TFTP or HTTP provider | `zcu104-net.yaml` |
| 3 | `s32z270` | TRACE32 loads the ELFs into RAM | `LoaderStrategy`, `Trace32Driver` (`t32marm`) | `s32z270.yaml` |
| 4 | `tc4dx` | TRACE32 programs the flash | `LoaderStrategy`, `Trace32Driver` (`t32mtc`) | `tc4dx.yaml` |
| 5 | `rh850` | `rfp-cli` programs the flash through an E2 | `LoaderStrategy`, `RFPDriver` | `rh850.yaml` |
| 6 | `k3-com260` | an SD card behind a USB-SD-Mux, written before every boot | `SDCardStrategy`, `USBSDMuxDriver`, `USBStorageDriver` | `k3-com260.yaml` |

### The labgrid dependency

labgrid is a Python package, installed with pip; it is not a submodule and
kao carries no copy of it. `requirements.txt` lists it, pinned, together
with labgrid-bao-boards and kao's other Python packages. kao imports labgrid
only for a physical board, so emulated platforms run without it.

```sh
pip install -r requirements.txt
```

kao checks the installed labgrid-bao-boards against the oldest version it
works with and tells you to run that command again when it is too old.

Any recent labgrid drives a board on the desk. For boards in a lab, install
the version the lab's coordinator runs, since client and coordinator must
agree on the protocol between them.

What comes from where:

1. labgrid provides the environment file format, the drivers for power,
   console, U-Boot, file providers and storage, and the whole remote side
   (coordinator, exporter, ssh transport).
2. labgrid-bao-boards provides the
   drivers labgrid lacks for the boards Bao runs on (booting a ZynqMP over
   JTAG, loading through TRACE32, programming with `rfp-cli`) and the boot
   strategies that sequence them. It is a second pip package that depends on labgrid
   alone; an environment file enables it with `imports: [labgrid_bao_boards]`.
3. kao provides `src/lab`: the session that opens the labgrid target and
   calls its strategy (`session.py`) and the reservation of a lab board
   (`remote.py`). It holds no board access code of its own.
4. The environment files in `src/lab/envs`: one per platform, describing
   the kind of board. It is used as it is on the desk and for a board in a
   lab.

### Desk or lab: how kao decides

The same environment file serves both. On the desk its `resources` are the
devices on this machine. With `--remote` kao reserves a board in the lab and
loads the file with three things replaced:

1. the `resources` become the reserved board (labgrid's `RemotePlace`), so
   the devices are whichever that board has;
2. a `ManualPowerDriver` becomes a `NetworkPowerDriver`, the lab's socket;
3. the `tools` paths of this machine are dropped: in a lab the vendor tools
   run on its server, from its `PATH`. Where the lab keeps them elsewhere,
   `tools` and `drivers` in `~/.config/kao/lab.yaml` give the paths and the
   driver settings that hold there, for example
   `drivers: {Trace32Driver: {sys: /opt/tools/t32}}`.

The other `drivers`, and so everything kao does, stay as they are. A file
that names a `RemotePlace` itself is used unchanged, for a lab that needs
other settings: pass it with `--lg-env`.

| # | | Desk | Lab |
|---|---|---|---|
| 1 | Devices | the ones the file matches on this machine | those of the board kao reserved |
| 2 | labgrid runs | in the kao process only | in the kao process, plus the lab's coordinator and exporter |
| 3 | Devices are reached | directly | through ssh to the exporter host (`LG_PROXY`), after asking the coordinator (`LG_COORDINATOR`) where they are |
| 4 | Reservation | none | kao reserves a free board and gives it back |
| 5 | Vendor tools (xsdb, TRACE32, rfp-cli) | installed here | installed on the exporter host |
| 6 | Run | `make tests ...` | `make tests ... KAO_REMOTE=y` |

kao always runs on your machine, next to the build. Nothing of kao runs in
the lab.

### A ZCU104 over JTAG

The default for the ZCU104. With the boot-mode switches (SW6) on JTAG the
board needs no SD card and no Ethernet. `src/lab/envs/zcu104.yaml` has the
board's one USB cable as console and JTAG and `ZynqMPJTAGBootDriver`, from
labgrid-bao-boards, as the loader: after the power cycle it runs `xsdb` to
put the PMU firmware, the FSBL, TF-A and U-Boot into RAM together with the
run image, then kao stops U-Boot at its prompt and jumps to the image. The
firmware is the set kao builds under
`wrkdir/platforms/firmware/prebuilt_firmware/zcu104-zynqmp`. `xsdb` (Vivado,
Vitis or Vivado Lab) must be in `PATH`, or named under `tools` in the
environment file.

```sh
make tests PLATFORM=zcu104
```

### A ZCU104 over the network

`src/lab/envs/zcu104-net.yaml` is for a board that boots from its SD card:
U-Boot fetches the run image from an HTTP provider on this machine. Copy it,
fill in this machine's address, serve the provider directory on port 80
(`sudo python3 -m http.server 80 --directory /srv/kao-http`), and:

```sh
LG_ENV=~/lab/zcu104-net.yaml make tests PLATFORM=zcu104
```

kao builds BOOT.bin under `wrkdir/platforms/firmware/prebuilt_firmware/`;
the SD card is not reachable from kao, so copy that BOOT.bin to the card's
boot partition once. Every run then power cycles the board, stops U-Boot at
its prompt, `dhcp` + `wget` the run image to 0x200000 and jumps to it.

Which way a ZCU104 boots is the environment file's choice of strategy:
`UBootLoaderStrategy` in `zcu104.yaml`, `UBootNetStrategy` here. The
strategy's `serverip` sets the provider's address as the board sees it, when
DHCP does not hand it out.

### Boards behind a debugger or a flash programmer

The S32Z270 and the TC4Dx are loaded by a Lauterbach TRACE32, the RH850 by
`rfp-cli` through an E2 emulator. Their environment files export the
debugger or the emulator as a `USBFlashableDevice` and bind the loader
driver to it.

```sh
make tests PLATFORM=s32z270
```

1. `s32z270`, `tc4dx`: after the power cycle kao starts PowerView without a
   window and runs the platform's script (`src/platforms/<platform>/t32.cmm`)
   with the run image and the guests as its arguments. The script starts the
   target itself, hence `go: false` on the driver. PowerView stays up during
   the test and is closed after it.
2. `rh850`: kao programs the guests' `.hex` files, then the run image at
   address 0, and `rfp-cli` resets the device into it.
3. The strategy's `settle` is how long it waits after power-on
   before it loads: a debugger fed from the board's own socket has to boot.

### A board that boots from an SD card

The K3 CoM260 boots from a card in a USB-SD-Mux; its internal storage, with
the vendor system, is left alone.

```sh
make tests PLATFORM=k3-com260
```

1. kao wraps the run image in the FIT the card's boot script loads
   (`bao.itb`), and the strategy builds a card image around it: the board's
   firmware at the offsets its boot ROM expects, and a `bootfs` partition
   with the script and the payload. The layout is the `card` setting of the
   strategy in `k3-com260.yaml`.
2. With the board off, the mux hands the card to this machine (or to the
   lab's server), the image is written, the card goes back and the board is
   powered on. U-Boot's script starts Bao with `bootm`; kao never types at a
   prompt.
3. The firmware (SpacemiT's OpenSBI and U-Boot at a pinned tag) is built by
   kao the first time, with `riscv64-unknown-linux-gnu-` from `PATH`; the
   card is built with `mkimage`, `mke2fs` and `sgdisk` on this machine, also
   for a board in a lab.

### Boards in a lab

A labgrid lab is a server that boards are wired to: its coordinator keeps
the boards (labgrid calls them places) and who holds each, its exporter
publishes their devices. kao runs on your machine as always and reaches the
board through ssh to that server. Describe the lab once, in
`~/.config/kao/lab.yaml`:

```yaml
coordinator: localhost:20408   # the lab's coordinator, as seen from the ssh host
proxy: lab                     # the ssh host everything is reached through
tries: 10                      # how often to try when every board is taken
wait: 30                       # seconds between tries
```

`proxy` is a host your ssh reaches without a password, typically an entry in
`~/.ssh/config`. kao asks that host which account your key logs in to and
holds the board as that account on that machine, whatever your user name is
here. A board kao holds is therefore also yours from a shell on the lab, and
the other way around (`user` and `host` in the file override what the host
answers). Then:

```sh
make tests PLATFORM=zcu104 KAO_REMOTE=y
python3 tests/kao/src/kao.py -p zcu104 --remote ...     # the same
```

1. kao asks the lab for the boards tagged `board=<platform>` and reserves the
   first free one. With all of them taken it waits and tries again, `tries`
   times, `wait` seconds apart (`--lab-tries`, `--lab-wait` override the
   file), and then stops with the reason the lab gave.
2. It runs with the platform's environment file, the devices being those
   of the board the lab handed out. `--lg-env` selects another file,
   `--lg-place` one board by name.
3. It gives the board back when the run ends, also after a failure or an
   interrupt.

Vendor tools run on the lab server, where the cable is, after labgrid copied
the images there; nothing but labgrid is needed on your machine. Console
bytes, power commands and file uploads travel over ssh as your own user.

What the lab must provide for kao: a place per board tagged
`board=<platform>`, the console named `console0`, and the JTAG cable,
debugger or emulator exported as a `USBFlashableDevice`. Without
`~/.config/kao/lab.yaml`, labgrid's own `LG_COORDINATOR` and `LG_PROXY` are
used.

## Driving kao from a project

A project's build system typically knows which sources apply to a platform
and can pass them on. Bao's `tests/tests.mk`, for example, selects the generic
tests plus the arch and platform subtrees that match `ARCH`, `ARCH_SUB`,
`ARCH_PROFILE` and `PLATFORM`, and checks its own ID convention with a script
before invoking kao:

```make
kao_src_dirs=$(wildcard $(kao_tests)/src/00_generic) \
    $(wildcard $(kao_tests)/src/01_arch/*_$(ARCH)) \
    $(wildcard $(kao_tests)/src/02_platform/*_$(PLATFORM))

tests:
	python3 $(kao_script) -p $(PLATFORM) -t $(KAO_TESTS) --hyp-srcs $(cur_dir) \
	    $(addprefix --tests-src , $(kao_src_dirs)) $(KAO_ARGS)
```

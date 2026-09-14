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
`--serial-port`, `--no-firmware-build`, `--no-toolchain-build`, `--wrkdir`.
Run with `-h` for the full list.

## Boards through labgrid

Boards can be driven through [labgrid](https://labgrid.readthedocs.io/)
instead of a fixed serial device. labgrid becomes the board access layer:
reservation, power, console, flashing and image transport come from an
environment file, and kao only asks for drivers by protocol. The same file
shape describes a board on the desk or one behind a labgrid exporter in a lab,
so kao never knows the difference.

```sh
pip install labgrid
python3 tests/kao/src/kao.py -p zcu104 --lg-env ~/lab/zcu104.yaml ...
LG_ENV=~/lab/zcu104.yaml make tests PLATFORM=zcu104     # same thing
```

Options: `--lg-env` (or `$LG_ENV`) selects the environment file and switches
the board path to labgrid; `--lg-place` (or `$LG_PLACE`) names the place for
a remote environment; `--flash` writes the boot firmware before running. The
firmware is also flashed whenever kao built it in the same invocation.

What kao expects from the target: a power driver, a console driver, and the
driver the platform's boot strategy needs. Platforms that boot through
U-Boot need a `UBootDriver` and a TFTP or HTTP provider: kao stages the run
image on the provider, interrupts autoboot, runs `dhcp` and fetches the
image, then jumps to it and hands the console to its logger. The optional
target option `serverip` sets the address of the provider as the board sees
it.

### Trying it without hardware

`src/lab/fakeboard/fakeboard.py` runs a QEMU instance dressed as a lab board:
a console on a TCP port that survives power cycles, power and flash over
HTTP, and a TFTP directory the board reaches through QEMU user networking.
`src/lab/envs/qemu-aarch64-virt.yaml` describes it for labgrid.

```sh
python3 tests/kao/src/lab/fakeboard/fakeboard.py       # in another terminal
LG_ENV=tests/kao/src/lab/envs/qemu-aarch64-virt.yaml make tests PLATFORM=qemu-aarch64-virt
```

The first run builds the QEMU firmware and flashes it into the fake board.
The firmware is the same one the local QEMU launch uses: U-Boot autoboots
after two seconds, and on a lab board kao interrupts that autoboot and drives
the prompt instead. Without `--lg-env` the QEMU platform keeps launching QEMU
locally as before; the fake board only exists to develop and test the labgrid
path.

### A ZCU104 on the desk

`src/lab/envs/zcu104.yaml` describes a ZCU104 connected to this machine:
the PS UART0 of its FTDI (matched by USB serial number, so the /dev name
does not matter), an EnerGenie EG-PMS2 outlet for power, and an HTTP
provider U-Boot fetches the run image from. Copy it, fill in the serial
number and this machine's address, serve the provider directory on port 80
(`sudo python3 -m http.server 80 --directory /srv/kao-http`), and:

```sh
LG_ENV=~/lab/zcu104.yaml make tests PLATFORM=zcu104
```

kao builds BOOT.bin under `wrkdir/platforms/firmware/prebuilt_firmware/`
as for any other run; the SD card is not reachable from kao, so copy that
BOOT.bin to the card's boot partition once. Every run then power cycles the board, stops U-Boot at its
prompt, `dhcp` + `wget` the run image to 0x200000 and jumps to it. Without an
EG-PMS2, switch the environment to `ManualPowerDriver` and kao asks you to
power cycle the board when it needs to.

### Boards in a lab

With a labgrid coordinator and exporter (see the lab repository for the
server side), a board is a place. The environment file then only lists the
drivers; the resources come from the place:

```sh
export LG_COORDINATOR=lab:20408 LG_PROXY=lab   # isolated exporter: everything tunnels through ssh to lab
labgrid-client -p zcu104-1 acquire
LG_ENV=tests/kao/src/lab/envs/zcu104-remote.yaml LG_PLACE=zcu104-1 make tests PLATFORM=zcu104
labgrid-client -p zcu104-1 release
```

`qemu-aarch64-virt-remote.yaml` is the same for a fake board served by the
lab host. Console bytes, power commands and file uploads travel over ssh to
the exporter host as your own user; the place lock is labgrid's.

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

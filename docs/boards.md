# Boards through labgrid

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

Options: `--remote` (or `$KAO_REMOTE`) runs on a board in a lab, see [lab.md](lab.md);
`--lg-env` (or `$LG_ENV`) selects another environment file; `--lg-place` (or `$LG_PLACE`) names the place for
a remote environment; `--flash` writes the boot firmware before running. The
firmware is also flashed whenever kao built it in the same invocation.

What kao expects from the target: a console driver and a boot strategy from
bao-labgrid-boards, which binds the power driver and whatever loads the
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

## The labgrid dependency

labgrid is a Python package, installed with pip; it is not a submodule and
kao carries no copy of it. `requirements.txt` lists it, pinned, together
with bao-labgrid-boards and kao's other Python packages. kao imports labgrid
only for a physical board, so emulated platforms run without it.

```sh
pip install -r requirements.txt
```

kao checks the installed bao-labgrid-boards against the oldest version it
works with and tells you to run that command again when it is too old.

Any recent labgrid drives a board on the desk. For boards in a lab, install
the version the lab's coordinator runs, since client and coordinator must
agree on the protocol between them.

What comes from where:

1. labgrid provides the environment file format, the drivers for power,
   console, U-Boot, file providers and storage, and the whole remote side
   (coordinator, exporter, ssh transport).
2. bao-labgrid-boards provides the
   drivers labgrid lacks for the boards Bao runs on (booting a ZynqMP over
   JTAG, loading through TRACE32, programming with `rfp-cli`) and the boot
   strategies that sequence them. It is a second pip package that depends on labgrid
   alone; an environment file enables it with `imports: [bao_labgrid_boards]`.
3. kao provides `src/lab`: the session that opens the labgrid target and
   calls its strategy (`session.py`) and the reservation of a lab board
   (`remote.py`). It holds no board access code of its own.
4. The environment files in `src/lab/envs`: one per platform, describing
   the kind of board. It is used as it is on the desk and for a board in a
   lab.

## Desk or lab: how kao decides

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
   `drivers: {Trace32Driver: {sys: /opt/tools/t32}}`. A lab with more than
   one TRACE32 installation or debugger says which one a board uses in
   the tags of its place (`t32_exe`, `t32_sys`, `t32_port`, `t32_node`);
   kao takes the driver's settings and the tool paths from them, before
   the file's.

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

## A ZCU104 over JTAG

The default for the ZCU104. With the boot-mode switches (SW6) on JTAG the
board needs no SD card and no Ethernet. `src/lab/envs/zcu104.yaml` has the
board's one USB cable as console and JTAG and `ZynqMPJTAGBootDriver`, from
bao-labgrid-boards, as the loader: after the power cycle it runs `xsdb` to
put the PMU firmware, the FSBL, TF-A and U-Boot into RAM together with the
run image, then kao stops U-Boot at its prompt and jumps to the image. The
firmware is the set kao builds under
`wrkdir/platforms/firmware/prebuilt_firmware/zcu104-zynqmp`. `xsdb` (Vivado,
Vitis or Vivado Lab) must be in `PATH`, or named under `tools` in the
environment file.

```sh
make tests PLATFORM=zcu104
```

## A ZCU104 over the network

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

## Boards behind a debugger or a flash programmer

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

## A board that boots from an SD card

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

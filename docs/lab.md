# Boards in a lab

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

A run that loses its connection to the lab (the network drops, the lab
restarts) cannot clean up: the board may stay powered and reserved. Switch
it off and release it with the lab's own tools, for example
`labgrid-client -p <place> power off` and `labgrid-client -p <place> release`
from a shell on the lab.

What the lab must provide for kao: a place per board tagged
`board=<platform>`, the console named `console0`, and the JTAG cable,
debugger or emulator exported as a `USBFlashableDevice`. A board loaded
through TRACE32 that does not use the lab's only installation carries the
tags `t32_exe`, `t32_sys`, `t32_port` and `t32_node` (the PowerView
executable, its system directory, the Remote API port and the debugger's
name). Without
`~/.config/kao/lab.yaml`, labgrid's own `LG_COORDINATOR` and `LG_PROXY` are
used.

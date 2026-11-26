# Running kao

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

"""
Copyright (c) Bao Project and Contributors. All rights reserved
SPDX-License-Identifier: Apache-2.0
CLI input parsing and validation for the Bao Kao Framework.
"""

import argparse
import os
from abc import ABC, abstractmethod


class InputProvider(ABC):  # pylint: disable=too-few-public-methods
    """Interface for runtime configuration providers."""

    @abstractmethod
    def kao_config(self, platforms=None):
        """Return validated runtime arguments."""


class CLI(InputProvider):
    """Command-line input provider."""

    @staticmethod
    def log_level():
        """Read the log level before parsing the full CLI."""
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("-l", "--log-level", default=1)
        args, _ = parser.parse_known_args()
        try:
            return int(args.log_level)
        except ValueError:
            return 1

    @staticmethod
    def wrkdir():
        """Read the working directory before parsing the full CLI."""
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument(
            "--wrkdir",
            default=os.path.join(os.getcwd(), "wrkdir"),
        )
        args, _ = parser.parse_known_args()
        return os.path.abspath(args.wrkdir)

    def kao_config(self, platforms=None):
        """Parse and validate framework CLI arguments."""
        parser = argparse.ArgumentParser(
            description="Bao Kao Testing Framework",
            formatter_class=argparse.RawTextHelpFormatter,
        )

        parser.add_argument(
            "-l",
            "--log-level",
            help=(
                "Verbosity of the framework and of the tests:\n"
                "0 - test results only, plus warnings and errors\n"
                "1 - one line per test with where failures happened, and the "
                "framework's main steps (default)\n"
                "2 - everything: 'Running' lines, messages of passing tests, "
                "every framework step"
            ),
            default=1,
        )

        parser.add_argument(
            "-e",
            "--echo",
            help=(
                "Output filtering mode:\n"
                "full - does not filter any information\n"
                "tf   - filters logging not produced by the framework\n"
                "none - filter every logging"
            ),
            default="tf",
        )

        plat_lst = ""
        if platforms:
            plat_lst += f"\nAvailable: {', '.join(platforms)}"

        parser.add_argument(
            "-p",
            "--platform",
            help="Target platform to run the tests on" + plat_lst,
            required=True,
            default="",
        )

        parser.add_argument(
            "--plat-virt-args",
            metavar="ARG1,ARG2,...",
            required=False,
            help=(
                "Additional platform-specific arguments for the virtual "
                "platforms, provided as a comma-separated list.\n"
                'For example: --plat-virt-args="GICV3"'
            ),
            default="",
        )

        parser.add_argument(
            "--lg-env",
            metavar="YAML",
            default=os.environ.get("LG_ENV"),
            help=(
                "labgrid environment file describing the board (console, power, "
                "loader). Defaults to $LG_ENV. Required for a physical board; "
                "emulated platforms run on this machine without it."
            ),
        )

        parser.add_argument(
            "--lg-place",
            metavar="NAME",
            default=os.environ.get("LG_PLACE"),
            help="labgrid place to use with a remote environment. Defaults to $LG_PLACE.",
        )

        parser.add_argument(
            "--remote",
            action="store_true",
            default=os.environ.get("KAO_REMOTE", "").lower() in ("1", "y", "yes", "true"),
            help=(
                "Run on a board of the labgrid lab described in ~/.config/kao/lab.yaml: "
                "kao reserves a free board of the platform, runs and gives it back. "
                "Defaults to $KAO_REMOTE."
            ),
        )

        parser.add_argument(
            "--lab-tries",
            type=int,
            metavar="N",
            default=None,
            help="With --remote: how often to try when every board is taken (default 10).",
        )

        parser.add_argument(
            "--lab-wait",
            type=float,
            metavar="SECONDS",
            default=None,
            help="With --remote: seconds between tries (default 30).",
        )

        parser.add_argument(
            "--flash",
            action="store_true",
            help="Write the boot firmware to the labgrid board before running.",
        )

        parser.add_argument(
            "-t",
            "--test",
            metavar="ID[,ID,...]",
            nargs="?",
            const="all",
            default=None,
            help=(
                "Comma-separated list of test IDs to execute, exactly as written in "
                "the KAO_TEST registrations. If --test is provided without IDs, all "
                "discovered tests are selected.\n"
                "Combine with --tags, --exclude-tags, --env and --test-exclude "
                "to narrow the selection."
            ),
        )

        parser.add_argument(
            "-x",
            "--test-exclude",
            metavar="ID[,ID,...]",
            help=(
                "Comma-separated list of test IDs to exclude from the selected tests.\n"
                "Can be combined with --test (including bare --test, "
                "which means all tests)."
            ),
            default=False,
        )

        parser.add_argument(
            "--tags",
            metavar="TAG[,TAG,...]",
            help=(
                "Comma-separated list of tags. Only tests carrying all of them "
                "are selected."
            ),
            default=None,
        )

        parser.add_argument(
            "--exclude-tags",
            metavar="TAG[,TAG,...]",
            help="Comma-separated list of tags. Tests carrying any of them are excluded.",
            default=None,
        )

        parser.add_argument(
            "--env",
            metavar="ENV[,ENV,...]",
            help=(
                "Comma-separated list of environments to run in. By default a test "
                "runs in every environment it declares that the platform provides."
            ),
            default=None,
        )

        parser.add_argument(
            "--no-logger",
            action="store_true",
            help="Disables logging functionality",
            default=False,
        )

        parser.add_argument(
            "--generate-id-readme",
            metavar="PATH",
            nargs="?",
            const="README.workload-ids.md",
            default=None,
            help=(
                "Print the discovered tests and exit.\n"
                "If PATH is omitted, writes to README.workload-ids.md"
            ),
        )

        parser.add_argument(
            "--no-firmware-build",
            action="store_true",
            help=(
                "Skips the firmware phase altogether, assuming the firmware is there.\n"
                "Not needed to save time: firmware that is up to date is not built again"
            ),
            default=False,
        )

        parser.add_argument(
            "--rebuild",
            action="store_true",
            help="Build the firmware again even when nothing it is made of changed",
            default=False,
        )

        parser.add_argument(
            "--no-toolchain-build",
            action="store_true",
            help="Skips toolchain download/build phase",
            default=False,
        )

        parser.add_argument(
            "-H",
            "--hypervisor",
            metavar="<bao|none>",
            required=False,
            help=(
                "Hypervisor mode to use (default: bao):\n"
                "bao  - build/run with Bao hypervisor\n"
                "none - run directly on platform without hypervisor\n"
                "Note: 'standalone' is accepted as a deprecated alias for 'none'."
            ),
            default="bao",
        )

        parser.add_argument(
            "--hyp-srcs",
            required=False,
            metavar="PATH",
            help=(
                "Path to hypervisor sources. Without -H argument, we assume "
                "that the sources are related to bao hypervisor."
            ),
            default="",
        )

        parser.add_argument(
            "--wrkdir",
            metavar="PATH",
            help="Directory used for generated sources and build artifacts",
            default=os.path.join(os.getcwd(), "wrkdir"),
        )

        parser.add_argument(
            "--tests-root",
            metavar="DIR",
            help=(
                "Directory holding the project's tests: src/ with the test sources "
                "and envs/ with the environments (default: ../tests relative to kao)"
            ),
            default=None,
        )

        parser.add_argument(
            "--tests-src",
            metavar="DIR|FILE",
            action="append",
            help=(
                "Test sources to scan, under <tests-root>/src: a directory (scanned "
                "non-recursively) or a file. Repeat for several. Without it the whole "
                "src/ tree is scanned."
            ),
            default=None,
        )

        parser.add_argument(
            "--envs",
            metavar="DIR",
            help="Directory holding the environments (default: <tests-root>/envs)",
            default=None,
        )

        args = parser.parse_args()
        return self.validate_args(args)

    @staticmethod
    def validate_args(args):
        """Validate parsed CLI args and normalize values."""

        def parse_csv_ids(csv_value, label):
            ids = [entry.strip() for entry in csv_value.split(",")]
            if not all(ids):
                raise ValueError(
                    f"{label} IDs cannot be empty. Please ensure all "
                    f"{label.lower()} IDs are valid."
                )
            return ids

        if args.platform.strip() == "":
            raise ValueError(
                "Platform cannot be empty. Please specify a valid platform "
                "using the -p or --platform argument."
            )

        if args.test is not None and args.test != "all":
            args.test = parse_csv_ids(args.test, "Test")

        if args.test_exclude:
            args.test_exclude = parse_csv_ids(args.test_exclude, "Excluded Test")

        def parse_csv_tokens(csv_value, label):
            if csv_value is None:
                return None
            tokens = [entry.strip().lower() for entry in csv_value.split(",")]
            if not all(tokens):
                raise ValueError(f"{label} list contains an empty entry.")
            return tokens

        for attr, label in (
            ("tags", "Tag"),
            ("exclude_tags", "Excluded tag"),
            ("env", "Environment"),
        ):
            setattr(args, attr, parse_csv_tokens(getattr(args, attr), label))

        valid_echo_options = {"full", "tf", "none"}
        if args.echo not in valid_echo_options:
            raise ValueError(
                f"Invalid echo option '{args.echo}'. Valid options are: "
                f"{', '.join(valid_echo_options)}."
            )

        hypervisor = str(args.hypervisor).strip().lower()
        if hypervisor == "standalone":
            hypervisor = "none"

        valid_hypervisors = {"bao", "none"}
        if hypervisor not in valid_hypervisors:
            raise ValueError(
                f"Invalid hypervisor '{args.hypervisor}'. Valid options are: "
                f"{', '.join(sorted(valid_hypervisors))}."
            )
        args.hypervisor = hypervisor

        if hypervisor == "bao" and not args.hyp_srcs:
            raise ValueError(
                "Bao hypervisor sources must be provided using --hyp-srcs."
            )

        return args

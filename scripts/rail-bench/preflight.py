# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Run the host simulation before building the isolated diagnostic."""
import subprocess
import sys

Import("env")  # type: ignore # pylint: disable=undefined-variable
subprocess.run([sys.executable, "scripts/tests/rail_bench.py"],
               cwd=env.subst("$PROJECT_DIR"), check=True)

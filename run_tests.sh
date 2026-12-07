#!/bin/bash

# Scribe Evolution unit tests (Unity, on a connected board).
#
# Usage: ./run_tests.sh [env]      env defaults to s3-pcb-test (the PCB)
#                                  other test env: c3-4mb-test
#
# The suite lives in test/test_firmware/ and is one program: PlatformIO builds
# every file in that folder together, and test_firmware.cpp is the only
# setup()/loop(). Network tests are compiled out (TEST_SKIP_NETWORK_TESTS), so
# the run never connects to WiFi with your credentials.
#
# This needs a board on USB and uploads firmware to it. Do not run it
# unattended, and never from CI without a board.

set -euo pipefail

ENV_NAME="${1:-s3-pcb-test}"

echo "Running Scribe Evolution unit tests on env: ${ENV_NAME}"
pio test -e "${ENV_NAME}" --verbose

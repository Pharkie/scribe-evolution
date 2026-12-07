# Scribe Evolution Testing Guide

## Overview

Unit tests use the PlatformIO Unity framework and run on a connected board.
They are not part of routine builds: building or running them is a separate,
deliberate step.

## Layout

```
test/
  unity_config.h            Unity output settings
  test_firmware/            the one test suite (one program)
    test_firmware.cpp       the only setup()/loop(): initialises, then runs every suite below
    test_character_mapping.cpp
    test_config_validation.cpp
    test_web_validation.cpp
    test_time_utils.cpp
    test_nvs_config.cpp
    test_memo_handler.cpp
    test_button_gpio_safety.cpp
    test_endpoint_integration.cpp   network only, compiled out by default
  manual/                   hardware probes, not unit tests, never run by pio test
    test_c3_fastled.cpp  test_littlefs_minimal.cpp  test_mqtt_poc.cpp
```

PlatformIO treats each folder named `test_*` under `test/` as one suite and
links every `.cpp` in it into a single program, so a suite may contain only one
`setup()` and one `loop()`. To add tests: write a `run_<name>_tests()` function
in a new file in `test/test_firmware/`, declare it `extern` in
`test_firmware.cpp`, and call it from `setup()`.

## Environments

| Env           | Board             | Notes                                |
| ------------- | ----------------- | ------------------------------------ |
| `s3-pcb-test` | Custom PCB (RevA) | Includes the PCB button pin checks   |
| `c3-4mb-test` | ESP32-C3 mini     | LEDs off (FastLED crashes on the C3) |

Both set `TEST_SKIP_NETWORK_TESTS`, so the runner never connects to WiFi and
never uses the credentials in `device_config.h`. The endpoint integration tests
are compiled out under that flag.

## Running

```bash
./run_tests.sh                  # s3-pcb-test
./run_tests.sh c3-4mb-test
npm test                        # same as the first
```

This uploads the test firmware to the attached board and reads the results over
serial. Do not run it with other firmware you care about on the board unless
you intend to reflash it.

## What is not covered

- No test builds or runs in CI. There is no CI yet.
- The pure logic (character mapping, validation, time) would run on the
  computer with a native PlatformIO env, but several of those headers include
  ESP-only libraries. Splitting them is a possible next step.
- The PCB's eFuse pins and flash layout are checked by hand, not by a test.

## Writing a test

```cpp
#include <unity.h>
#include "../../src/utils/character_mapping.h"

void test_ascii_passes_through()
{
    TEST_ASSERT_EQUAL_STRING("Hello", cleanString("Hello").c_str());
}

void run_example_tests()
{
    RUN_TEST(test_ascii_passes_through);
}
```

## Debugging failures

- Read the serial output: Unity prints the file, line and message of each failure.
- A suite that does not link usually has a second `setup()` or `loop()`
  somewhere in `test/test_firmware/`.
- A hang right after boot is usually a mutex or singleton used before
  `initializeGlobalTestEnvironment()` has run.

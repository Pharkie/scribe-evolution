// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef BOARD_PINS_H
#define BOARD_PINS_H

// The board type comes from a build flag in platformio.ini

#if defined(BOARD_ESP32C3_MINI)
    #include "boards/esp32c3_mini.h"
#elif defined(BOARD_ESP32S3_MINI)
    #include "boards/esp32s3_mini.h"
#elif defined(BOARD_ESP32S3_CUSTOM_PCB)
    #include "boards/esp32s3_custom_pcb.h"
#else
    #error "No board type defined! Set BOARD_ESP32C3_MINI, BOARD_ESP32S3_MINI, or BOARD_ESP32S3_CUSTOM_PCB in platformio.ini"
#endif

#endif // BOARD_PINS_H

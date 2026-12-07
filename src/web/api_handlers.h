// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_HANDLERS_H
#define API_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>
#include <core/shared_types.h>
#include <utils/json_helpers.h>
#include "validation.h"

#include "api_system_handlers.h"
#include "api_config_handlers.h"

#ifdef ENABLE_LEDS
#include "api_led_handlers.h"
#endif

#endif // API_HANDLERS_H

# Configuration

Scribe Evolution keeps its settings in two places:

1. **`src/config/device_config.h`**: first-boot values you compile in.
2. **NVS** (the ESP32's settings storage): the values the device actually uses.
   You change them in the web interface under Settings.

On boot the firmware reads every setting from NVS. A setting that is not in NVS
yet (a new board, or after an erase) is filled from `device_config.h` and saved.
After that, `device_config.h` is not read again for that setting: changing it
and reflashing does nothing until the setting is erased from NVS.

## device_config.h

Copy the example, then fill in what you want the board to start with:

```bash
cp src/config/device_config.h.example src/config/device_config.h
```

The file is git-ignored. If it is missing, the first build copies the example
for you, with placeholder values, and the board starts in setup mode (see the
[Quick Start Guide](quick-start.md)).

| Setting | What it is |
| --- | --- |
| `defaultWifiSSID`, `defaultWifiPassword` | Your WiFi network (2.4 GHz) |
| `defaultDeviceOwner` | The printer's name. Its web address becomes `http://scribe-<name>.local` |
| `defaultTimezone` | An IANA time zone, for example `Europe/London` |
| `defaultMqttEnabled`, `defaultMqttServer`, `defaultMqttPort`, `defaultMqttUsername`, `defaultMqttPassword` | Remote printing (see [MQTT Integration](mqtt-integration.md)) |
| `defaultEnableUnbiddenInk`, `defaultChatgptApiToken`, `defaultAnthropicApiKey`, `defaultGoogleApiKey` | Unbidden Ink, the AI content feature, and the key for your AI provider |
| `defaultUnbiddenInkStartHour`, `defaultUnbiddenInkEndHour`, `defaultUnbiddenInkFrequencyMinutes` | When Unbidden Ink prints, and how often |

You can leave every value as a placeholder and set it all from the web
interface instead. Filling them in saves typing after a flash erase.

## Pins

The PCB's default pins (printer, buttons, LEDs) come from
`src/config/boards/esp32s3_custom_pcb.h`. The pins in use are NVS settings,
changed under Settings, and the web interface only offers pins that are safe
on the board.

## Starting again

To go back to the values in `device_config.h`, erase the flash and reflash
both images (see [Build Instructions](build-instructions.md)):

```bash
pio run -e s3-pcb-dev -t erase
```

## Keeping secrets out of the repo

`device_config.h` holds your WiFi password and API keys and is compiled into
the firmware. Keep it private. The release script (`npm run firmware`) builds
from a copy with every string replaced by a placeholder, and
`npm run config:check` tells you whether `device_config.h.example` holds a real
value before you commit it.

The web interface never shows a stored password or API key. It shows whether
one is set; leaving the field empty keeps the stored one.

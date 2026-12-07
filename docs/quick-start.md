# Quick Start Guide - Scribe Evolution Thermal Printer

## Step 1: Download Scribe Evolution Firmware

1. Download the firmware for the Scribe Evolution PCB from the [Releases](https://github.com/Pharkie/scribe-evolution/releases) page
2. Extract the zip file to get `scribe-<env>-complete.bin`.

## Step 2: Connect Your Board

1. Connect your ESP32 board to your computer via USB
2. Find your ESP32 port: Windows → Device Manager COM port; macOS → ls /dev/cu.\*; Linux → ls /dev/ttyUSB\* /dev/ttyACM. Replace below where the instructions say `/dev/cu.usbmodem1101`.

## Step 3: Flash the Firmware

You'll need `esptool` to flash the firmware. More info further down.

### Step 3a: Erase flash

```bash
esptool --port /dev/cu.usbmodem1101 erase-flash
```

### Step 3b: Flash firmware

```bash
esptool --port /dev/cu.usbmodem1101 --baud 460800 write-flash 0x0 scribe-s3-pcb-prod-complete.bin
```

The image is `scribe-<env>-complete.bin`, one file flashed at address `0x0`:

- `scribe-s3-pcb-prod-complete.bin`: the Scribe Evolution custom PCB (ESP32-S3, 8 MB flash)

The firmware is built for the PCB only. For an ESP32-S3 mini or ESP32-C3 dev board, [release v0.2.2](https://github.com/Pharkie/scribe-evolution/releases/tag/v0.2.2) has the last pre-built images.

## Step 4: Power up!

1. **Disconnect** your ESP32
2. Connect the thermal printer to the PCB. GPIO43 (default; configurable) connects to printer RX.
3. **Power up** your ESP32. Cross fingers 🤞

> 💡 **Power**: Use a separate 2.4A+ power supply for the thermal printer. Most USB ports can't power your thermal printer, due to the high power demands. With low current, you will get weird behaviour.

> Don't let the printer draw power from your board pins - always a separate power supply.

## Step 5: Setup

1. **Connect** to the setup network `Scribe-setup`. The password is unique to your printer. It is printed on the setup slip when the printer enters setup mode (and shown in the serial banner).
2. **Open browser** and visit `http://192.168.4.1` or wait for the Scribe Evolution setup page to appear.
3. **Configure your settings**:
   - WiFi
   - Device name (e.g., "Bob")
   - Timezone
4. **Choose "Save and Restart"**

Your Scribe Evolution will restart and connect to your WiFi network.

After connecting to your WiFi:

Open `http://scribe-XXXXXX.local` in a browser, where XXXXXX is your device name.

## Step 6: Set Up MQTT for Remote Printing (Optional)

### Setup MQTT to:

- **🖨️ Send privately to your friends** - connect multiple Scribe Evolution devices to print between them
- **🌍 Print from anywhere in the world**
- **🏠 Home automation integration** - have your smart home or Apple Shortcuts send text to your printer

### MQTT Server Setup

1. **Go to [HiveMQ Cloud](https://www.hivemq.com/)**
2. **Create account** (free tier) and **create a cluster**
3. **Note down**:
   - Server URL (e.g., `your-cluster.s1.eu.hivemq.cloud`)
   - Port (usually `8883`)
   - Username and password
4. **In your Scribe Evolution web interface** → Settings → MQTT:
   - Enable MQTT
   - Enter server details
   - Test connection
   - Save settings
   - Poke friends

## Need Help?

- **Documentation**: See the `/docs` folder in the repo
- **Issues**: Report problems on GitHub Issues (https://github.com/Pharkie/scribe-evolution/issues)
- **Community**: Join GitHub Discussions (https://github.com/Pharkie/scribe-evolution/discussions)

Welcome to the Scribe Evolution community! 🎉

## Where to get esptool

### Using pip (Recommended)

```bash
pip install esptool
```

### Using Homebrew (macOS)

```bash
brew install esptool
```

### Download esptool binary

Download from [espressif/esptool releases](https://github.com/espressif/esptool/releases)

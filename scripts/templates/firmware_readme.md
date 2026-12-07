# Scribe Firmware Release

Built on: {build_date}

## Flashing Instructions:

**Step 1: Erase flash**

```bash
esptool --port /dev/cu.usbmodem1101 erase-flash
```

**Step 2: Flash firmware**

```bash
esptool --port /dev/cu.usbmodem1101 --baud 460800 write-flash 0x0 scribe-{environment}-complete.bin
```

Replace `/dev/cu.usbmodem1101` with your actual port e.g. Windows: COM3, macOS: /dev/cu.usbserial-\*

Your Scribe Evolution will start a wifi network "Scribe-setup" with a password unique to your printer. The printer prints it on a setup slip when it enters setup mode (it is also shown in the serial banner). Connect to it and navigate to http://192.168.4.1 to access the setup screen if it doesn't appear automatically.

## More details

Check out `/docs/quick-start.md`

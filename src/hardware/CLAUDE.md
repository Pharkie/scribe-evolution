# Hardware: printer and buttons

Printer (CSN-A4L class, 9600 baud on UART1, `printer.cpp`):

- Pins come from the NVS settings, with defaults in
  `src/config/boards/esp32s3_custom_pcb.h`: TX 43, RX 44, DTR 15. RX is set
  up but never read.
- The printer is mounted upside down. `configureInternal()` sends ESC @, the
  heating settings, then ESC { 1 (180 degree rotation), at boot and again at
  the start of every print job (about 350 ms), because the printer forgets
  them whenever its power comes on after the ESP32's: USB first and the
  rocker later, or after its eFuse trips. Rotation also reverses the line
  order, so `printWrappedInternal()` prints lines last to first and the
  header after the body.
- The printer's power rail has an eFuse, switched on (GPIO 9 HIGH) in
  `initialize()` just before the UART starts, which stops boot gibberish.
  The eFuse is believed to be the latch-off kind: after a fault only a power
  cycle (or a full reboot) brings the printer back. Nothing re-arms it yet.
- DTR is driven as an output, HIGH. On CSN printers DTR is probably the
  printer's busy output, so this may fight it and does no flow control. Open
  question; don't build on it.
- `PrinterManager` methods take its mutex through `ManagerLock`; the
  `...Internal` methods expect the caller to hold it.

Buttons (`hardware_buttons.cpp`): four, active low, polled from `loop()`.
A short press acts on release, a long press (2 s) acts while held. Each
press, release and long press logs one `BUTTONS` NOTICE line, numbered 1-4
as on the settings page. Rate limits are in `system_constants.h`.

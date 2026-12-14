<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/ScribeLogoMain-white.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/ScribeLogoMain-black.svg">
    <img alt="Scribe Evolution Logo" src="docs/assets/ScribeLogoMain-black.svg" width="80%" />
  </picture>
</p>

> [!WARNING]
> Local printing is locked in current source builds pending
> [A4L commissioning](docs/a4l-commissioning.md). Leave replacements
> disconnected. Older images can print at boot.

<br>
<br>

<p align="center">
  <table>
    <tr>
      <td colspan="2">
        <img src="docs/assets/Scribe-evolution-demo.gif" alt="Scribe Evolution Demo" width="100%" />
      </td>
    </tr>
    <tr>
      <td width="50%">
        <img src="docs/assets/News-printing.gif" alt="Scribe News Printing Demo" width="100%" />
      </td>
      <td width="50%">
        <img src="docs/assets/Scribe-original-hardware.jpeg" alt="Scribe Original Hardware" width="100%" />
      </td>
    </tr>
  </table>
</p>

**Print Magic. Share Securely. Poke Friends.**

Scribe Evolution is a delightful, small thermal printer you can use from your phone or laptop. Print quick notes, to‑dos, recipes, riddles, quotes, or little surprises. Keep it on a desk, the kitchen counter, or anywhere you want instant hard copy.

### Reasons to love it

- **Instant printing**: Tear‑and‑go notes in seconds — no ink, no fuss, on supercheap paper.
- **Use any device**: Use the friendly web app at `http://scribe‑[name].local`
- **Private by default**: Runs securely on your network.
- **Remote printing (optional)**: Print from anywhere — set up remote printing ([learn more](docs/mqtt-integration.md))
- **Home automation**: Integrate with Home Assistant automations ([guide](docs/home-assistant/README.md))
- **Scheduled slips** from [Apple Shortcuts or your own agent](mcp/schedule.md) keep prompts and schedules on your phone or computer.
- **Share between friends or rooms**: Send any message between Scribe Evolution devices

## Quick Start

### 🚀 **Ready to Go?**

**👉 [Quick Start Guide - Flash the Pre-built Firmware →](docs/quick-start.md)**

Get your Scribe printer running in minutes with pre-built firmware. No coding changes needed.

---

### Hardware setup

- The Scribe Evolution custom PCB (ESP32‑S3, 8 MB flash). The firmware targets this board only: for an ESP32‑S3 mini or ESP32‑C3 Supermini dev board, build [release v0.2.3](https://github.com/Pharkie/scribe-evolution/releases/tag/v0.2.3), the last one that supported them ([v0.2.2](https://github.com/Pharkie/scribe-evolution/releases/tag/v0.2.2) has pre-built images for them)
- CSN‑A4L thermal printer (or compatible) and paper
- 5V power supply (2.4A+ recommended, important)

Start with the [illustrated RevA assembly guide (two-page PDF)](docs/assembly.pdf).
See the [hardware guide](docs/hardware.md) and the [RevA base assembly and button wiring guide](enclosure/first-base.md).

### Optional extras

The firmware also supports 4 x physical buttons and an addressable LED strip, but you can add these later.

### Learn more

- **Quick Start**: [Flash pre‑built firmware](docs/quick-start.md)
- **Troubleshooting**: [Common issues and fixes](docs/troubleshooting.md)
- [Print from Codex or another MCP client](mcp/README.md) locally or to a named MQTT contact.
- **Remote printing**: [MQTT integration](docs/mqtt-integration.md), [Home Assistant](docs/home-assistant/README.md), and [Apple Shortcuts](docs/apple-shortcuts.md)
- **Docs index**: [See all guides](docs/index.md)

## Acknowledgments

Thanks to UrbanCircles for the original Project Scribe.

For more, see [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md).

## Disclaimer

See [DISCLAIMER.md](DISCLAIMER.md).

## License

Commercial use is not free — a commercial license is required. See `LICENSE` for full terms (CC BY‑NC‑SA 4.0).

© 2025 Adam Knowles. All rights reserved.

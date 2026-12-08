// Store for the diagnostics page: what a person wants at a glance
// (firmware, uptime, heap, flash, WiFi, MQTT) and the character test.

import {
  loadDiagnostics,
  loadConfiguration,
  printLocalContent,
  powerCyclePrinter,
} from "../api/diagnostics.js";

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatUptime(ms) {
  const seconds = Math.floor(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (days > 0) return `${days}d ${hours % 24}h`;
  if (hours > 0) return `${hours}h ${minutes % 60}m`;
  if (minutes > 0) return `${minutes}m ${seconds % 60}s`;
  return `${seconds}s`;
}

export function createDiagnosticsOverviewStore() {
  return {
    // error: the first load failed (the error card replaces the page).
    // cycleError and printError: that action failed (shown beside its button)
    loaded: false,
    error: null,
    // microcontroller block of /api/diagnostics
    mc: null,
    // /api/config
    config: null,

    printing: false,
    printError: null,

    cycling: false,
    cycleError: null,
    cycleQueued: false,

    async loadData() {
      try {
        const [diagnostics, config] = await Promise.all([
          loadDiagnostics(),
          loadConfiguration(),
        ]);
        this.mc = diagnostics.microcontroller;
        this.config = config;
      } catch (error) {
        console.error("Diagnostics load failed:", error);
        this.error = error.message;
      } finally {
        this.loaded = true;
      }
    },

    get firmwareVersion() {
      return this.config.device.firmwareVersion;
    },

    get uptime() {
      return formatUptime(this.mc.uptimeMs);
    },

    get resetReason() {
      return this.mc.resetReason;
    },

    get restartCulprit() {
      return this.mc.restartCulprit;
    },

    get safeMode() {
      return this.mc.safeMode;
    },

    get unscopedConfigReads() {
      return this.mc.unscopedConfigReads;
    },

    get printQueueWaiting() {
      return this.mc.printQueueWaiting;
    },

    get minFreeHeapText() {
      return formatBytes(this.mc.memory.minFreeHeap);
    },

    // [task name, bytes of stack never used] for each task; null when the
    // task is not running
    get stacks() {
      return Object.entries(this.mc.stackHighWater).map(([name, bytes]) => [
        name,
        bytes === null ? "not running" : formatBytes(bytes),
      ]);
    },

    get heapPercent() {
      return (this.mc.memory.usedHeap / this.mc.memory.totalHeap) * 100;
    },

    get heapText() {
      const m = this.mc.memory;
      return `${formatBytes(m.usedHeap)} used of ${formatBytes(m.totalHeap)} (${formatBytes(m.freeHeap)} free)`;
    },

    get largestBlockText() {
      return formatBytes(this.mc.memory.largestFreeBlock);
    },

    // The firmware sets this when the largest block is too small for TLS
    get heapFragmented() {
      return this.mc.memory.heapFragmented;
    },

    get flashUsed() {
      return this.mc.flash.appPartition.used + this.mc.flash.filesystem.used;
    },

    get flashPercent() {
      return (this.flashUsed / this.mc.flash.totalChipSize) * 100;
    },

    get flashText() {
      return `${formatBytes(this.flashUsed)} used of ${formatBytes(this.mc.flash.totalChipSize)}`;
    },

    get wifi() {
      return this.config.device.wifi;
    },

    get mqtt() {
      return this.config.mqtt;
    },

    barClass(percent) {
      if (percent < 50) return "bg-green-500 dark:bg-green-400";
      if (percent < 80) return "bg-yellow-500 dark:bg-yellow-400";
      return "bg-red-500 dark:bg-red-400";
    },

    async powerCycle() {
      this.cycling = true;
      this.cycleError = null;
      this.cycleQueued = false;
      try {
        await powerCyclePrinter();
        this.cycleQueued = true;
      } catch (error) {
        console.error("Printer power-cycle failed:", error);
        this.cycleError = error.message;
      } finally {
        this.cycling = false;
      }
    },

    async printCharacterTest() {
      this.printing = true;
      this.printError = null;
      try {
        const response = await fetch("/resources/character-test.txt");
        if (!response.ok) {
          throw new Error(
            `Could not load the character test: HTTP ${response.status}`,
          );
        }
        await printLocalContent(await response.text());
      } catch (error) {
        console.error("Character test failed:", error);
        this.printError = error.message;
      } finally {
        this.printing = false;
      }
    },
  };
}

import { buildPrintTopic } from "../config/mqtt.js";
import {
  loadConfiguration,
  loadMemos,
  generateUserMessage,
  printLocalContent,
  printMQTT,
  executeQuickAction,
  sendTrackedMQTT,
  loadSentSlips,
  markSentSlipsSeen,
} from "../api/index.js";
import { apiFetch, errorMessage } from "../api/http.js";

// How often the printer list is fetched. Equals printerPollIntervalMs in
// src/config/system_constants.h: change both together.
const printerPollIntervalMs = 15000;

// How often this printer's paper state is fetched. Equals paperPollIntervalMs
// in src/config/system_constants.h: change both together.
const paperPollIntervalMs = 5000;

const printerFaults = new Map([
  ["temperatureOrVoltage", "Printer temperature or voltage warning"],
  ["unrecoverable", "Printer fault"],
  ["cutter", "Printer cutter fault"],
  ["statusUnavailable", "Printer status unavailable"],
]);

// A slip in one of these states was not printed
const badSlipStates = ["failed", "full", "offline", "conflict"];

// The sent-slip pill: the first group with any slip sets its wording and colour
const sentPillGroups = [
  {
    tone: "bad",
    includes: (slip) => !slip.seen && badSlipStates.includes(slip.state),
    words: (slips) => (slips.every((slip) => slip.notSent) ? "not sent" : "failed"),
  },
  { tone: "wait", includes: (slip) => !slip.seen && slip.state === "unconfirmed", words: () => "unconfirmed" },
  // Held stays until it ends, seen or not. "sent": not one of this printer's own waiting prints
  { tone: "wait", includes: (slip) => slip.state === "held", noun: "sent slip", words: () => "waiting" },
  {
    tone: "good",
    includes: (slip) => !slip.seen && slip.state === "sent" && slip.waited,
    words: () => "printed after a wait",
  },
];

let sentSlipsRequest = null;
let seenRequest = null;
let paperPollRequest = null;
let printerQueueRequest = null;

async function fetchPrinterState(signal) {
  const response = await apiFetch("/api/printer", { signal, cache: "no-store" });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}

// The element that had focus when a modal opened; focus goes back to it when
// the modal closes
let modalOpener = null;

function returnFocus() {
  if (modalOpener !== null) {
    modalOpener.focus();
    modalOpener = null;
  }
}

// Confetti helpers to enforce consistent per-container parameters
async function fireConfetti3D(options = {}) {
  if (typeof confetti === "undefined") return Promise.resolve();
  const base = {};
  // Enforce container-level consistency (last wins)
  return confetti("confetti-3d", {
    ...base,
    ...options,
    flat: false,
    zIndex: 100,
    disableForReducedMotion: true,
  });
}

function fireConfetti2D(options = {}) {
  if (typeof confetti === "undefined") return Promise.resolve();
  const base = {};
  // Enforce container-level consistency (last wins)
  return confetti("confetti-2d", {
    ...base,
    ...options,
    flat: true,
    zIndex: 100,
    disableForReducedMotion: true,
  });
}

/**
 * Create Alpine.js index store with data loading
 * @returns {Object} Alpine.js store object
 */
export function createIndexStore() {
  const store = {
    // Core state. error: the first load failed (the error card replaces the
    // page). actionError: a print or quick action failed (shown beside its
    // button, the page stays)
    error: null,
    actionError: null,
    loaded: false,
    data: {},

    // Form state
    message: "",
    selectedPrinter: "local-direct",
    submitting: false,
    // True for two seconds after a print went out: the Scribe button shows
    // the logo's sparkles in the colour of what was sent
    sentFlash: false,
    memoSent: false,
    sentTimer: null,

    // Printer state
    // Other printers on the MQTT broker, from GET /api/printers: the
    // discovered list and this board's own printer id, null until the first
    // answer (and always null when MQTT is off)
    discoveredPrinters: null,
    ourPrinterId: null,
    // Cached status from the board, null until the first answer
    printerState: null,
    printQueue: null,
    issueTarget: null,
    queueOpen: false,
    queueError: false,
    // Slips sent to other printers, from GET /api/sent-slips: null until the
    // first answer, and always in firmware without print receipts
    sentSlips: null,
    sentOpen: false,
    sentError: false,

    // UI state
    overlayVisible: false,
    overlayPrinterData: null,
    overlayPrinterName: "",
    overlayPrinterType: "mqtt",
    copyError: null,

    // Active quick action (only one can be active at a time)
    activeQuickAction: null,

    // Memo state
    // memos: [{id, content}] for the four memos, null until GET /api/memos
    // answers (each time the modal opens). memoError: that load or a memo
    // print failed, shown in the modal.
    memoModalVisible: false,
    memos: null,
    memoError: null,
    printing: false,

    // The page renders only after the config loaded, so this is always set
    get maxChars() {
      return this.data.config.device.maxCharacters;
    },

    get charCount() {
      return this.message.length;
    },

    get charCountText() {
      const count = this.charCount;
      const max = this.maxChars;
      if (count > max) {
        const over = count - max;
        return `${count}/${max} characters (${over} over limit)`;
      }
      return `${count}/${max} characters`;
    },

    get charCountClass() {
      const count = this.charCount;
      const max = this.maxChars;
      const percentage = count / max;

      if (count > max) {
        // Over 100% - red and bold
        return "text-red-600 dark:text-red-400 font-semibold";
      } else if (percentage >= 0.9) {
        // 90-100% - yellow warning
        return "text-yellow-700 dark:text-yellow-300 font-medium";
      } else {
        // Under 90% - normal gray
        return "text-gray-500 dark:text-gray-400";
      }
    },

    get canSubmit() {
      return (
        this.message.trim().length > 0 &&
        this.charCount <= this.maxChars &&
        !this.submitting &&
        !this.localTrackedPrintBusy &&
        !this.localPrinterLeftOff &&
        !this.selectedPrinterGone
      );
    },

    // A remote printer was selected and has since dropped out of the polled
    // list: nothing is sent until the user chooses a printer again
    get selectedPrinterGone() {
      return (
        this.discoveredPrinters !== null &&
        !this.printers.some((printer) => printer.value === this.selectedPrinter)
      );
    },

    get gonePrinterText() {
      const name = this.selectedPrinter.slice(buildPrintTopic("").length);
      return `Printer "${name}" is no longer available. Select a printer to send to.`;
    },

    // Local admission is closed during commissioning, faults and active jobs.
    get printerLeftOff() {
      return this.printerState !== null && this.printerState.leftOff === true;
    },

    // Prints for this printer are refused while it is left off
    get localPrinterLeftOff() {
      return this.printerLeftOff && this.selectedPrinter === "local-direct";
    },

    printerIssue(printer) {
      if (printer.unavailable) return "Unavailable";
      const state = printer.isLocal ? this.printerState : printer.data;
      if (state?.paper === "out") return "Paper out or lid open";
      if (state?.leftOff && state.printBlockedReason?.startsWith("Printer safety stop")) return "Printer safety stop";
      if (state?.paper === "error") return printerFaults.get(state.printerFault) ?? "Printer not responding";
      if (state?.leftOff) return "Unavailable";
      return "";
    },

    get issuePrinter() {
      return this.issueTarget && this.printerOptions.find(p => p.value === this.issueTarget);
    },

    get activeIssue() {
      return this.issuePrinter ? this.printerIssue(this.issuePrinter) : "";
    },

    get issueAdvice() {
      const printer = this.issuePrinter;
      if (!printer) return "";
      if (printer.unavailable) return "This printer is offline. Choose another printer or wait for it to reconnect.";
      const state = printer.isLocal ? this.printerState : printer.data;
      if (state?.paper === "out") {
        return printer.isLocal
          ? "Check the paper roll and close the lid. Waiting prints resume automatically when paper is detected."
          : "The printer needs paper or its lid is open. Ask its owner to check the roll and close the lid.";
      }
      if (state?.paper === "error" && printerFaults.has(state.printerFault)) {
        return printer.isLocal
          ? "Waiting prints are paused. The board will recheck automatically. Leave existing jobs in the queue."
          : "The remote printer is reporting a fault. Ask its owner to check the printer before sending again.";
      }
      if (state?.leftOff) return state.printBlockedReason || "Local printing is unavailable.";
      return printer.isLocal
        ? "Check the printer power and data cable. The printer will be checked again automatically."
        : "The remote printer isn’t responding. Ask its owner to check the printer.";
    },

    get localTrackedPrint() {
      return this.selectedPrinter === "local-direct" && this.printerState?.paperCheck === true;
    },

    get localTrackedPrintBusy() {
      return this.localTrackedPrint && (
        this.submitting || this.printing || this.activeQuickAction !== null
      );
    },

    get localWaitingText() {
      const waiting = this.printerState?.waiting;
      return waiting > 0 ? `${waiting} waiting` : "";
    },

    // Built into this firmware or not: without them nothing new is asked for
    get receiptsOn() {
      return this.data.config.mqtt.receipts === true;
    },

    get sentPill() {
      if (this.sentSlips === null) return null;
      for (const group of sentPillGroups) {
        const slips = this.sentSlips.slips.filter(group.includes);
        if (slips.length === 0) continue;
        const noun = group.noun ?? "slip";
        const plural = slips.length === 1 ? noun : `${noun}s`;
        return { tone: group.tone, text: `${slips.length} ${plural} ${group.words(slips)}` };
      }
      return null;
    },

    get hasUnseenSlips() {
      return this.sentSlips !== null && this.sentSlips.slips.some((slip) => !slip.seen);
    },

    slipTone(slip) {
      if (badSlipStates.includes(slip.state)) return "bad";
      return slip.state === "unconfirmed" || slip.state === "held" ? "wait" : "quiet";
    },

    slipRoute(slip) {
      const from = slip.button === null ? "Web" : `Button ${slip.button}`;
      return [`To ${slip.to}`, from, slip.sentAt].filter(Boolean).join(" · ");
    },

    slipResult(slip) {
      switch (slip.state) {
        case "pending":
          return "Waiting for a reply.";
        case "accepted":
          return `In the queue at ${slip.to}, not printed yet.`;
        case "held":
          return `Waiting to print at ${slip.to}.`;
        case "unconfirmed":
          return "Unconfirmed. It may still print, so don’t send it again.";
        case "sent":
          if (!slip.waited) return "Printed.";
          return slip.endedAt === null ? "Printed after a wait." : `Printed at ${slip.endedAt}, after a wait.`;
        case "full":
          return `Not printed: the queue at ${slip.to} was full.`;
        case "failed":
          return slip.notSent ? "Not sent." : `Failed at ${slip.to}. Part of it may have printed.`;
        case "offline":
          return `Not sent: ${slip.to} was offline.`;
        case "conflict":
          return `Rejected: ${slip.to} already had a different slip with this number.`;
      }
    },

    refreshSentSlips() {
      if (sentSlipsRequest) return sentSlipsRequest;
      sentSlipsRequest = loadSentSlips()
        .then((sent) => {
          this.sentSlips = sent;
          this.sentError = false;
        })
        .catch((error) => {
          console.error("Failed to load the sent slips:", error);
          this.sentError = true;
        })
        .finally(() => {
          sentSlipsRequest = null;
        });
      return sentSlipsRequest;
    },

    async pollSentSlips() {
      await this.refreshSentSlips();
      setTimeout(() => this.pollSentSlips(), paperPollIntervalMs);
    },

    openSentSlips() {
      this.sentOpen = true;
      void this.refreshSentSlips();
    },

    // While the list is open. Only what it has shown is marked
    markSentSeen() {
      if (seenRequest) return;
      seenRequest = markSentSlipsSeen(this.sentSlips.revision)
        .then(async () => {
          await sentSlipsRequest; // One that began before the board marked them
          await this.refreshSentSlips();
        })
        .catch((error) => {
          console.error("Failed to mark the sent slips seen:", error);
        })
        .finally(() => {
          seenRequest = null;
        });
    },

    // A slip for another printer. False when it is not known to have arrived
    async sendRemotePrint(header, body, topic, onAccepted) {
      if (!this.receiptsOn) {
        await printMQTT(header, body, topic);
        onAccepted?.();
        return true;
      }
      try {
        return (await sendTrackedMQTT(header, body, topic, onAccepted)) !== "unconfirmed";
      } finally {
        void this.refreshSentSlips();
      }
    },

    openQueue() {
      this.queueOpen = true;
      void this.refreshPrinterQueue();
    },

    closeQueue() {
      this.queueOpen = false;
      void this.refreshPrinterQueue();
    },

    get submitLabel() {
      if (this.sentFlash) return "Sent";
      return this.localPrinterLeftOff ? "Local printing unavailable" : "Scribe";
    },

    get printerOptions() {
      const options = this.printers;
      if (this.selectedPrinterGone) {
        options.push({
          value: this.selectedPrinter,
          name: this.selectedPrinter.slice(buildPrintTopic("").length),
          icon: "megaphone",
          printerId: "missing:" + this.selectedPrinter,
          unavailable: true,
        });
      }
      return options;
    },

    notePrintSent(memo = false) {
      this.sentFlash = true;
      this.memoSent = memo;
      clearTimeout(this.sentTimer);
      this.sentTimer = setTimeout(() => {
        this.sentFlash = false;
        this.memoSent = false;
      }, 2000);
    },

    // Initialize store
    async loadData() {
      try {
        await this.loadConfig();

        // Always initialize local printer, conditionally initialize remote (MQTT) discovery
        this.pollPaper();
        if (this.receiptsOn) this.pollSentSlips();
        if (this.data.config.mqtt.enabled === true) {
          this.initializeRemotePrinterDiscovery();
        }
      } catch (error) {
        console.error("Index: Config loading failed:", error);
        this.error = error.message;
      } finally {
        this.loaded = true;
      }
    },

    // Load configuration
    async loadConfig() {
      this.data.config = await loadConfiguration();

      if (this.data.config.device === undefined) {
        throw new Error("Device configuration is missing from server");
      }
      if (this.data.config.device.printerName === undefined) {
        throw new Error("Printer name configuration is missing from server");
      }
      if (this.data.config.device.maxCharacters === undefined) {
        throw new Error(
          "Maximum characters validation configuration is missing from server",
        );
      }
    },

    // Initialize remote printer (MQTT) discovery
    initializeRemotePrinterDiscovery() {
      this.pollPrinters();
    },

    // The printers to choose from: this board, then the other printers the
    // poll found. This board's own printer is not listed again as a remote one.
    get printers() {
      const printers = [
        {
          value: "local-direct",
          icon: "home",
          name: "Local direct",
          printerId: "local",
          isLocal: true,
        },
      ];
      if (this.discoveredPrinters === null) return printers;
      for (const printer of this.discoveredPrinters) {
        if (printer.printerId === this.ourPrinterId) continue;
        printers.push({
          value: buildPrintTopic(printer.name),
          icon: "megaphone",
          name: printer.name,
          printerId: printer.printerId,
          isLocal: false,
          data: printer,
        });
      }
      return printers;
    },

    selectPrinter(value) {
      if (this.selectedPrinter === value) return;
      this.queueOpen = false;
      this.selectedPrinter = value;
      void this.refreshPrinterQueue();
    },

    async sendLocalPrint(content, tracked, onAccepted) {
      try {
        await printLocalContent(content, tracked, onAccepted);
      } catch (error) {
        if (tracked) void this.refreshPrinterState();
        throw error;
      }
    },

    // Submit form
    async handleSubmit(event) {
      if (event) event.preventDefault();

      if (!this.canSubmit) return;

      const target = this.selectedPrinter;
      const tracked = this.localTrackedPrint;
      const draft = this.message;
      const clearAcceptedDraft = () => {
        if (this.message === draft) this.message = "";
      };
      this.submitting = true;
      this.actionError = null;
      let arrived = true;

      try {
        // Step 1: Generate structured content with MESSAGE header using user-message endpoint
        const contentResult = await generateUserMessage(draft.trim(), target);

        if (!contentResult.header || !contentResult.body) {
          throw new Error("Failed to generate message content");
        }

        // Step 2: Print the formatted content
        if (target === "local-direct") {
          // For local printing, combine header + body into formatted string
          const formattedContent =
            contentResult.header + "\n\n" + contentResult.body;
          await this.sendLocalPrint(formattedContent, tracked, clearAcceptedDraft);
        } else {
          // For MQTT printing, use structured data
          arrived = await this.sendRemotePrint(
            contentResult.header,
            contentResult.body,
            target,
            clearAcceptedDraft,
          );
        }

        // An unconfirmed slip is no success: the sent-slip pill says so
        if (arrived) {
          this.notePrintSent();
          void this.triggerSubmitCelebration().catch((error) => {
            console.error("Submit celebration failed:", error);
          });
        }
      } catch (error) {
        console.error("Submit error:", error);
        this.actionError = error.message;
      } finally {
        this.submitting = false;
      }
    },

    // Quick actions
    async sendQuickAction(action) {
      // Prevent double-clicking while any action is in progress
      if (this.activeQuickAction || this.localTrackedPrintBusy) {
        return;
      }
      if (this.selectedPrinterGone) {
        this.actionError = this.gonePrinterText;
        return;
      }

      const target = this.selectedPrinter;
      const tracked = this.localTrackedPrint;
      this.actionError = null;
      try {
        // Set active action - Alpine.js will reactively update the UI
        this.activeQuickAction = action;

        // A worker job on the device: the button shows "Scribing" until it is done
        const result = await executeQuickAction(action);

        if (!result.header) {
          this.actionError = "No content received from server";
          return;
        }

        // Format content based on target printer
        if (target === "local-direct") {
          // For local printing, combine header + body into formatted string
          // POKE's body is empty: print the header alone
          const formattedContent = result.body
            ? result.header + "\n\n" + result.body
            : result.header;
          await this.sendLocalPrint(formattedContent, tracked);
        } else {
          // For MQTT printing, use structured data (POKE's body is "")
          if (!(await this.sendRemotePrint(result.header, result.body, target))) return;
        }

        this.notePrintSent();
        // 🎊 Trigger confetti celebration for successful quick action!
        void this.triggerQuickActionCelebration(action).catch((error) => {
          console.error("Quick action celebration failed:", error);
        });

        // Note: No success toast - button state change provides feedback
      } catch (error) {
        console.error("Error sending quick action:", error);
        this.actionError = error.message;
      } finally {
        this.activeQuickAction = null;
      }
    },

    // Handle textarea keydown
    handleTextareaKeydown(event) {
      // Enter to submit (unless Shift is held for newline)
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        if (this.canSubmit) {
          this.handleSubmit(event);
        }
      }
    },

    // Printer info overlay
    showLocalPrinterInfo() {
      const deviceConfig = this.data.config.device;
      const localPrinterData = {
        name: deviceConfig.printerName,
        ipAddress: deviceConfig.ipAddress,
        mdns: deviceConfig.mdns,
        status: "online",
        firmwareVersion: deviceConfig.firmwareVersion,
        chipModel: deviceConfig.chipModel,
        timezone: deviceConfig.timezone,
        lastPowerOn: deviceConfig.bootTime,
      };

      this.showPrinterOverlay(localPrinterData, localPrinterData.name, "local");
    },

    showPrinterOverlay(printerData, printerName, printerType = "mqtt") {
      modalOpener = document.activeElement;
      this.overlayPrinterData = printerData;
      this.overlayPrinterName = printerName;
      this.overlayPrinterType = printerType;
      this.copyError = null;
      this.overlayVisible = true;
    },

    closePrinterOverlay() {
      this.overlayVisible = false;
      this.overlayPrinterData = null;
      returnFocus();
    },

    // Get formatted printer overlay data
    get overlayData() {
      if (!this.overlayPrinterData) return null;

      const printerData = this.overlayPrinterData;
      const printerType = this.overlayPrinterType;

      const topic =
        printerType === "mqtt"
          ? buildPrintTopic(this.overlayPrinterName)
          : null;
      const ipAddress = printerData.ipAddress;
      const mdns = printerData.mdns;
      const firmwareVersion = printerData.firmwareVersion;
      const chipModel = printerData.chipModel;
      const printerIcon =
        printerType === "local"
          ? window.getIcon("home", "w-6 h-6")
          : window.getIcon("megaphone", "w-6 h-6");

      // Format last power on time
      let lastPowerOnText = "Not available";
      if (printerData.lastPowerOn) {
        try {
          let powerOnTime;
          if (typeof printerData.lastPowerOn === "string") {
            powerOnTime = new Date(printerData.lastPowerOn);
          } else if (typeof printerData.lastPowerOn === "number") {
            const timestamp =
              printerData.lastPowerOn < 10000000000
                ? printerData.lastPowerOn * 1000
                : printerData.lastPowerOn;
            powerOnTime = new Date(timestamp);
          } else {
            powerOnTime = new Date(printerData.lastPowerOn);
          }

          const now = new Date();
          const diffMs = now.getTime() - powerOnTime.getTime();
          const lastPowerOnRelative = this.formatTimeDifference(diffMs);
          const lastPowerOnAbsolute = powerOnTime.toLocaleString(undefined, {
            year: "numeric",
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
            hour12: false,
          });

          lastPowerOnText = `${lastPowerOnRelative}${lastPowerOnAbsolute ? ` (${lastPowerOnAbsolute})` : ""}`;
        } catch (e) {
          lastPowerOnText = "Invalid date";
        }
      }

      const timezone = printerData.timezone;

      return {
        topic,
        ipAddress,
        mdns,
        firmwareVersion,
        chipModel,
        printerIcon,
        lastPowerOnText,
        timezone,
      };
    },

    // Copy topic to clipboard; true when it was copied. A failure shows in the
    // printer details beside the copy button.
    async copyTopic(topic) {
      this.copyError = null;
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(topic);
        } else {
          // Fallback
          const textarea = document.createElement("textarea");
          textarea.value = topic;
          textarea.style.position = "fixed";
          textarea.style.left = "-999999px";
          textarea.style.top = "-999999px";
          document.body.appendChild(textarea);
          textarea.focus();
          textarea.select();
          document.execCommand("copy");
          document.body.removeChild(textarea);
        }
        return true;
      } catch (error) {
        console.error("Failed to copy:", error);
        this.copyError =
          "Could not copy the topic. Select it and copy it by hand.";
        return false;
      }
    },

    // Format time difference
    formatTimeDifference(diffMs) {
      const diffSeconds = Math.floor(diffMs / 1000);
      const diffMinutes = Math.floor(diffSeconds / 60);
      const diffHours = Math.floor(diffMinutes / 60);
      const diffDays = Math.floor(diffHours / 24);

      if (diffDays > 0) {
        return `${diffDays} day${diffDays > 1 ? "s" : ""} ago`;
      } else if (diffHours > 0) {
        return `about ${diffHours} hour${diffHours > 1 ? "s" : ""} ago`;
      } else if (diffMinutes >= 2) {
        return `${diffMinutes} mins ago`;
      } else if (diffMinutes === 1) {
        return "A minute ago";
      } else if (diffSeconds > 30) {
        return "30 seconds ago";
      } else {
        return "Just now";
      }
    },

    // Toast management removed in favor of inline error state

    // Confetti Celebration Methods
    async triggerQuickActionCelebration(action) {
      if (typeof confetti !== "undefined") {
        const buttonElement = document.querySelector(
          `[data-action="${action}"]`,
        );
        const buttonRect = buttonElement?.getBoundingClientRect();

        // Different effects for different actions
        switch (action) {
          case "riddle":
            // 🧩 Puzzle pieces effect for riddles
            await fireConfetti3D({
              count: 100,
              spread: 70,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
              colors: ["#f59e0b", "#eab308", "#facc15", "#fde047"], // Yellow tones
              shapes: ["star", "circle"],
            });
            break;

          case "joke":
            // 😄 Happy burst for jokes
            await fireConfetti2D({
              count: 40,
              spread: 90,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
              colors: ["#10b981", "#34d399", "#6ee7b7", "#a7f3d0"], // Emerald tones
              shapes: ["emoji"],
              startVelocity: 25,
              shapeOptions: {
                emoji: {
                  value: ["🤭", "😝", "🤣"],
                },
              },
              scalar: 3,
              gravity: 0.9,
              drift: 0.7,
            });
            break;

          case "quote":
            // ✨ Elegant sparkles for quotes
            await fireConfetti3D({
              count: 80,
              spread: 45,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
              colors: ["#8b5cf6", "#a78bfa", "#c4b5fd", "#e0e7ff"], // Purple tones
              scalar: 0.8,
              shapes: ["star"],
            });
            break;

          case "quiz":
            // 🎯 Target burst for quiz
            await fireConfetti3D({
              count: 120,
              spread: 360,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
              colors: ["#06b6d4", "#67e8f9", "#a5f3fc", "#cffafe"], // Cyan tones
              startVelocity: 45,
              shapes: ["star"],
              decay: 0.85,
            });
            break;

          case "news":
            // 📰 Ticker tape rectangles for news
            // Pre-color the SVG per burst and disable runtime replaceColor to avoid src-level caching issues
            const makeTickerTapeSrc = (hex) => {
              const svg =
                "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 50 30'>" +
                `<rect width='50' height='30' fill='${hex}'/>` +
                "</svg>";
              return "data:image/svg+xml;utf8," + encodeURIComponent(svg);
            };

            const base = {
              count: Math.ceil(80 / 6),
              spread: 100,
              startVelocity: 60,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
              shapes: ["image"],
              scalar: 1.5,
              gravity: 0.9,
              drift: 0.5,
            };

            const whiteSrc = makeTickerTapeSrc("#ffffff");
            const graySrc = makeTickerTapeSrc("#9ca3af");
            const blackSrc = makeTickerTapeSrc("#000000");

            // Fire all confetti bursts simultaneously with all three colors in each burst
            // This avoids race conditions with separate Promise.all calls
            await fireConfetti3D({
              ...base,
              count: 80, // Total count: 20 white + 40 gray + 20 black
              shapeOptions: {
                image: [
                  {
                    src: whiteSrc,
                    replaceColor: false,
                    width: 50,
                    height: 30,
                  },
                  {
                    src: graySrc,
                    replaceColor: false,
                    width: 50,
                    height: 30,
                  },
                  {
                    src: graySrc,
                    replaceColor: false,
                    width: 50,
                    height: 30,
                  },
                  {
                    src: blackSrc,
                    replaceColor: false,
                    width: 50,
                    height: 30,
                  },
                ],
              },
            });
            break;

          case "memo":
            // 📝 Pink sparkles for memos
            await fireConfetti3D({
              count: 100,
              spread: 60,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
              colors: ["#ec4899", "#f472b6", "#f9a8d4", "#fce7f3"], // Pink tones to match pink button
              scalar: 0.9,
              startVelocity: 30,
            });
            break;

          case "poke":
            // 👍 Sky blue filled thumbs-up for poke
            const filledThumbsUpSvg =
              "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='#0ea5e9' aria-hidden='true'>" +
              "<path d='M7.493 18.5c-.425 0-.82-.236-.975-.632A7.48 7.48 0 0 1 6 15.125c0-1.75.599-3.358 1.602-4.634.151-.192.373-.309.6-.397.473-.183.89-.514 1.212-.924a9.042 9.042 0 0 1 2.861-2.4c.723-.384 1.35-.956 1.653-1.715a4.498 4.498 0 0 0 .322-1.672V2.75A.75.75 0 0 1 15 2a2.25 2.25 0 0 1 2.25 2.25c0 1.152-.26 2.243-.723 3.218-.266.558.107 1.282.725 1.282h3.126c1.026 0 1.945.694 2.054 1.715.045.422.068.85.068 1.285a11.95 11.95 0 0 1-2.649 7.521c-.388.482-.987.729-1.605.729H14.23c-.483 0-.964-.078-1.423-.23l-3.114-1.04a4.501 4.501 0 0 0-1.423-.23h-.777ZM2.331 10.727a11.969 11.969 0 0 0-.831 4.398 12 12 0 0 0 .52 3.507C2.28 19.482 3.105 20 3.994 20H4.9c.445 0 .72-.498.523-.898a8.963 8.963 0 0 1-.924-3.977c0-1.708.476-3.305 1.302-4.666.245-.403-.028-.959-.5-.959H4.25c-.832 0-1.612.453-1.918 1.227Z'/>" +
              "</svg>";
            const filledThumbsUpSvgDataUrl =
              "data:image/svg+xml;utf8," +
              encodeURIComponent(filledThumbsUpSvg);

            await fireConfetti2D({
              count: 25,
              spread: 70,
              startVelocity: 20,
              gravity: 0.95,
              drift: 0.5,
              decay: 0.95,
              scalar: 2.4,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
              colors: ["#0ea5e9"],
              shapes: ["image"],
              shapeOptions: {
                image: [
                  {
                    src: filledThumbsUpSvgDataUrl,
                    replaceColor: false,
                    width: 48,
                    height: 48,
                  },
                ],
              },
            });
            break;

          default:
            // Default celebration
            await fireConfetti3D({
              count: 100,
              spread: 70,
              position: buttonRect
                ? {
                    x:
                      ((buttonRect.left + buttonRect.width / 2) /
                        window.innerWidth) *
                      100,
                    y:
                      ((buttonRect.top + buttonRect.height / 2) /
                        window.innerHeight) *
                      100,
                  }
                : { x: 50, y: 60 },
            });
        }
      }
    },

    async triggerSubmitCelebration() {
      if (typeof confetti !== "undefined") {
        const submitButton = document.querySelector("#main-submit-btn");
        const buttonRect = submitButton?.getBoundingClientRect();

        // 🖨️ Printer celebration with single blue burst
        const origin = buttonRect
          ? {
              x: (buttonRect.left + buttonRect.width / 2) / window.innerWidth,
              y: (buttonRect.top + buttonRect.height / 2) / window.innerHeight,
            }
          : { y: 0.6 };

        // Single blue burst celebration
        await fireConfetti3D({
          count: 200,
          spread: 100,
          position: {
            x: origin.x * 100,
            y: origin.y * 100,
          },
          colors: ["#3b82f6", "#60a5fa", "#93c5fd", "#dbeafe"], // Blue tones only
          scalar: 1.5,
        });
      }
    },

    // Navigation
    goToSettings() {
      window.location.href = "/settings/"; // New modular settings overview page
    },

    // Fetch the four memos; a failure shows in the modal, not as empty memos
    async loadMemosFromAPI() {
      try {
        const memosData = await loadMemos();
        this.memos = [
          { id: 1, content: memosData.memo1 },
          { id: 2, content: memosData.memo2 },
          { id: 3, content: memosData.memo3 },
          { id: 4, content: memosData.memo4 },
        ];
      } catch (error) {
        console.error("Failed to load memos:", error);
        this.memoError = error.message;
      }
    },

    async showMemoModal() {
      modalOpener = document.activeElement;
      this.memoModalVisible = true;
      this.memos = null;
      this.memoError = null;
      await this.loadMemosFromAPI();
    },

    closeMemoModal() {
      this.memoModalVisible = false;
      returnFocus();
    },

    async printMemo(memoId) {
      if (this.printing || this.localTrackedPrintBusy) return;
      this.memoError = null;
      if (this.selectedPrinterGone) {
        this.memoError = this.gonePrinterText;
        return;
      }

      const target = this.selectedPrinter;
      const tracked = this.localTrackedPrint;
      try {
        this.printing = true;

        // Step 1: Get processed memo content (clean GET request)
        const response = await apiFetch(`/api/memo/${memoId}`);

        if (!response.ok) {
          throw new Error(await errorMessage(response));
        }

        const memoData = await response.json();
        if (!memoData.header || !memoData.body) {
          throw new Error("No memo content received");
        }

        // Step 2: Print using the same method as other buttons
        if (target === "local-direct") {
          // Format as string for local printing
          const formattedContent = memoData.header + "\n\n" + memoData.body;
          await this.sendLocalPrint(formattedContent, tracked);
        } else {
          // Send structured data for MQTT printing
          if (!(await this.sendRemotePrint(memoData.header, memoData.body, target))) {
            this.closeMemoModal();
            return;
          }
        }

        this.notePrintSent(true);
        this.closeMemoModal();

        // Pink sparkle confetti celebration (keep the confetti!)
        if (window.confetti) {
          void fireConfetti3D({
            count: 100,
            colors: ["#ec4899", "#f472b6", "#f9a8d4", "#fce7f3"],
            startVelocity: 30,
            spread: 360,
            ticks: 60,
            position: { x: 50, y: 50 },
          }).catch((error) => {
            console.error("Memo celebration failed:", error);
          });
        }
      } catch (error) {
        console.error("Failed to print memo:", error);
        this.memoError = error.message;
      } finally {
        this.printing = false;
      }
    },

    // Fetch the discovered remote printers (MQTT) now and every
    // printerPollIntervalMs. The next fetch is scheduled when this one ends, so
    // a slow device is never asked twice at once.
    async pollPrinters() {
      try {
        const response = await apiFetch("/api/printers");
        if (!response.ok) {
          throw new Error((await response.json()).error);
        }
        const data = await response.json();
        this.discoveredPrinters = data.discoveredPrinters;
        this.ourPrinterId = data.ourPrinterId;
      } catch (error) {
        console.error("Failed to load the remote printers (MQTT):", error);
      }
      setTimeout(() => this.pollPrinters(), printerPollIntervalMs);
    },

    async refreshPrinterQueue() {
      printerQueueRequest?.abort();
      if (!this.queueOpen || !this.localWaitingText) {
        this.queueError = false;
        this.printQueue = null;
        return;
      }

      const request = new AbortController();
      printerQueueRequest = request;
      try {
        const response = await apiFetch("/api/printer/queue", {
          cache: "no-store",
          signal: request.signal,
        });
        if (!response.ok) throw new Error(await errorMessage(response));
        const { jobs } = await response.json();
        if (!request.signal.aborted) {
          this.queueError = false;
          this.printQueue = jobs;
        }
      } catch (error) {
        if (!request.signal.aborted) {
          console.error("Failed to load the print queue:", error);
          this.queueError = true;
          this.printQueue = null;
        }
      } finally {
        if (printerQueueRequest === request) printerQueueRequest = null;
      }
    },

    updatePrinterState(state) {
      this.printerState = state;
      void this.refreshPrinterQueue();
    },

    // The board monitors paper independently of the browser.
    async refreshPrinterState() {
      paperPollRequest?.abort();
      const request = new AbortController();
      paperPollRequest = request;
      try {
        const state = await fetchPrinterState(request.signal);
        if (!request.signal.aborted) this.updatePrinterState(state);
      } catch (error) {
        if (!request.signal.aborted) {
          console.error("Failed to load the paper state:", error);
          this.updatePrinterState(null);
        }
      } finally {
        if (paperPollRequest === request) paperPollRequest = null;
      }
    },

    async pollPaper() {
      await this.refreshPrinterState();
      setTimeout(() => this.pollPaper(), paperPollIntervalMs);
    },
  };

  return store;
}

// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef PRINTER_DISCOVERY_H
#define PRINTER_DISCOVERY_H

#include <Arduino.h>
#include <ArduinoJson.h>
#include <vector>
#include "shared_types.h"
#include "receipt_protocol.h"

void handlePrinterDiscovery();
void publishPrinterStatus();
void onPrinterStatusMessage(const String &topic, const String &payload);
std::vector<DiscoveredPrinter> getDiscoveredPrinters();
String getPrinterId();

// How to reach the printer behind a print topic
ReceiptProtocol::Route remoteRouteFor(const String &printTopic);
// The name a printer advertised, or "" when discovery does not know the ID
String printerNameFor(const String &printerId);
String getFirmwareVersion();
String createOfflinePayload();

#endif

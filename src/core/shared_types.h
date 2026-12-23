// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef SHARED_TYPES_H
#define SHARED_TYPES_H

#include <Arduino.h>
#include <vector>

/**
 * @brief Structure to hold discovered printer information
 */
struct DiscoveredPrinter
{
    String printerId;
    String name;
    String firmwareVersion;
    String chipModel;
    String mdns;
    String ipAddress;
    String status;
    String lastPowerOn;
    String timezone;
    String printerFault; // Optional peer-reported hold reason
    String paper; // "in", "out", "error", "unknown" ("lidOpen" from older firmware); empty when its status has no paper field
    int receiptVersion = 0; // Advertised print receipt protocol, 0 for none. Set only with mqttReceiptsEnabled
    unsigned long lastSeen;
};

#endif // SHARED_TYPES_H

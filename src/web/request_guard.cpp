// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "api_access_handlers.h"
#include "http_access.h"
#include "request_guard.h"
#include "validation.h"
#include <config/config.h>
#include <core/logging.h>
#include <core/network.h>
#include <core/config_utils.h>
#include <core/config_loader.h>
#include <WiFi.h>

// Strip an optional ":port" from a Host value
static String hostWithoutPort(const String &host)
{
    int colon = host.lastIndexOf(':');
    if (colon < 0)
    {
        return host;
    }
    return host.substring(0, colon);
}

bool isAllowedHost(AsyncWebServerRequest *request)
{
    // Runs as a static-file filter too, outside guardedHandler's scope: until
    // mDNS has registered (never, in safe mode) the name comes from settings
    ConfigScope configScope;

    String host = hostWithoutPort(request->host());
    if (host.length() == 0)
    {
        return false;
    }

    // AP mode: the setup DNS server answers every name with the AP address,
    // so only the bare AP address proves the page was loaded from this device
    if (isAPMode())
    {
        return host.equals(WiFi.softAPIP().toString());
    }

    String mdns = String(getMdnsHostname().c_str());
    return host.equalsIgnoreCase(WiFi.localIP().toString()) ||
           host.equalsIgnoreCase(mdns + ".local") ||
           host.equalsIgnoreCase(mdns);
}

bool isSameOriginRequest(AsyncWebServerRequest *request)
{
    if (request->hasHeader("Origin"))
    {
        String origin = request->getHeader("Origin")->value();
        String expected = String("http://") + request->host();
        if (!origin.equalsIgnoreCase(expected))
        {
            return false;
        }
    }

    if (request->hasHeader("Sec-Fetch-Site"))
    {
        String site = request->getHeader("Sec-Fetch-Site")->value();
        if (!site.equalsIgnoreCase("same-origin"))
        {
            return false;
        }
    }

    return true;
}

void releaseRequestBody(AsyncWebServerRequest *request)
{
    if (request->_tempObject)
    {
        delete static_cast<String *>(request->_tempObject);
        request->_tempObject = nullptr;
    }
}

static void rejectRequest(AsyncWebServerRequest *request, int code, const char *reason)
{
    LOG_WARNING("WEB", "Refused %s from %s: %s", request->url().c_str(),
                request->client()->remoteIP().toString().c_str(), reason);
    releaseRequestBody(request);
    request->send(code, "application/json", String("{\"error\":\"") + reason + "\"}");
}

void guardedHandler(AsyncWebServerRequest *request,
                    std::function<void(AsyncWebServerRequest *)> handler)
{
    if (!isAllowedHost(request))
    {
        rejectRequest(request, 403, "Host not allowed");
        return;
    }

    if (!isSameOriginRequest(request))
    {
        rejectRequest(request, 403, "Cross-origin request refused");
        return;
    }

    if (!request->hasHeader(requestGuardHeaderName) ||
        request->getHeader(requestGuardHeaderName)->value() != requestGuardHeaderValue)
    {
        rejectRequest(request, 403, "Missing X-Scribe-Request header");
        return;
    }

    if (request->contentLength() > (size_t)maxJsonPayloadSize)
    {
        rejectRequest(request, 413, "Request body too large");
        return;
    }

    if (request->contentLength() > 0)
    {
        String contentType = request->contentType();
        contentType.toLowerCase();
        if (!contentType.startsWith("application/json"))
        {
            rejectRequest(request, 415, "Content-Type must be application/json");
            return;
        }
    }

    if (!HttpAccess::permits(HttpAccess::selected, request->method() == HTTP_GET,
                             request->method() == HTTP_POST, request->url().c_str()))
    {
        rejectRequest(request, 403, "Disabled by board HTTP policy");
        return;
    }

    setRateLimitClient(request->client()->remoteIP());

    // The whole request reads one settings snapshot; a save in it moves the
    // scope to the new settings (ConfigManager::update)
    ConfigScope configScope;

    switch (identifyCaller(request))
    {
    case HttpAccess::Verdict::Allow:
        break;
    case HttpAccess::Verdict::UnknownKey:
        rejectRequest(request, 401, "Unknown or revoked access key");
        return;
    case HttpAccess::Verdict::KeyRequired:
        rejectRequest(request, 401, "Access key required. Create one in Settings, Automations");
        return;
    case HttpAccess::Verdict::MissingGrant:
        rejectRequest(request, 403, "This access key does not allow that");
        return;
    case HttpAccess::Verdict::PageOnly:
        rejectRequest(request, 403, "Access keys are managed on the Automations page");
        return;
    }

    handler(request);

    // Free any body the handler did not consume (the library would free() it,
    // leaking the String's buffer)
    releaseRequestBody(request);
}

#!/usr/bin/env python3
"""
Shared configuration cleaning utilities.
Contains the single source of truth for secret detection and replacement patterns.
"""

import re
import sys


# Names whose values are not secrets and may keep a real value in the
# public example file. Everything else is blanked. Keep this list short:
# adding a name here publishes whatever value the owner has set.
NON_SECRET_STRING_NAMES = {
    "defaultTimezone",
}

# A string declaration: optional static/const/constexpr, a string type, the
# name, "=", then one or more adjacent quoted literals (C++ joins them).
#   static const char *name = "value";
#   const char *const name = "a" "b";
#   static const String name = "value";
#   static const std::string name = "value";
#   static const char name[] = "value";
#   #define NAME "value"
_LITERAL = r'"(?:[^"\\]|\\.)*"'
_LITERALS = rf"{_LITERAL}(?:\s*{_LITERAL})*"
_DECLARATION = re.compile(
    r"(?P<head>(?:static\s+|const\s+|constexpr\s+|inline\s+)*"
    r"(?:(?:const\s+)?char\s*\*\s*(?:const\s+)?"
    r"|char\s+(?=\w+\s*\[)"
    r"|(?:const\s+)?(?:Arduino\s*)?String\s+"
    r"|(?:const\s+)?std::string\s+)"
    r"(?P<name>\w+)(?:\s*\[\s*\])?\s*=\s*)"
    rf"(?P<value>{_LITERALS})",
)
_DEFINE = re.compile(
    rf"(?P<head>^[ \t]*#\s*define\s+(?P<name>\w+)[ \t]+)(?P<value>{_LITERALS})",
    re.MULTILINE,
)

# Friendly placeholder names for the fields the example file documents.
# Any other name gets YOUR_<NAME IN CAPITALS>. Passwords, API keys and tokens
# are empty strings: a placeholder there would be saved for a missing NVS key
# and then show up as a configured secret.
_KNOWN_PLACEHOLDERS = {
    "defaultWifiSSID": "YOUR_WIFI_SSID",
    "defaultWifiPassword": "",
    "defaultDeviceOwner": "YOUR_DEVICE_NAME",
    "defaultMqttServer": "YOUR_MQTT_SERVER.hivemq.cloud",
    "defaultMqttUsername": "YOUR_MQTT_USERNAME",
    "defaultMqttPassword": "",
    "defaultChatgptApiToken": "",
    "defaultAnthropicApiKey": "",
    "defaultGoogleApiKey": "",
    "betterStackToken": "",
    "betterStackEndpoint": "YOUR_BETTERSTACK_ENDPOINT",
}


def placeholder_for(name):
    """Return the placeholder text that replaces the value of `name`."""
    if name in _KNOWN_PLACEHOLDERS:
        return _KNOWN_PLACEHOLDERS[name]
    snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).upper()
    return f"YOUR_{snake}"


def get_placeholder_keywords():
    """
    Return keywords indicating a value is a placeholder, not a secret.
    """
    return ["YOUR_"]


def _is_placeholder(literals):
    """True when the value is empty or already a YOUR_* placeholder."""
    text = "".join(re.findall(_LITERAL, literals))
    inner = text.replace('""', "")
    return inner.strip('"') == "" or inner.lstrip('"').startswith("YOUR_")


def get_secret_patterns():
    """
    Kept for callers that list the cleaner's rules: returns the declaration
    patterns used to find string values. Fail-closed cleaning is done by
    clean_secrets_from_content, which blanks every string declaration that is
    not on the NON_SECRET_STRING_NAMES allow-list.
    """
    return [(_DECLARATION.pattern, None), (_DEFINE.pattern, None)]


def get_suspicious_patterns():
    """
    Patterns that flag a value that looks like a secret even in a place the
    declaration rule does not reach (a comment, an unusual declaration).
    Used as a second net after cleaning.
    """
    return [
        (r'"sk-[A-Za-z0-9\-_]{8,}"', "OpenAI or Anthropic style API key"),
        (r'"AIza[A-Za-z0-9\-_]{8,}"', "Google API key"),
        (r"sk-ant-[A-Za-z0-9\-_]{6,}", "Anthropic API key"),
        (r"sk-[A-Za-z0-9\-_]{20,}", "API key with sk- prefix"),
        (r"AIza[A-Za-z0-9\-_]{20,}", "Google API key"),
        (r'"[A-Za-z0-9+/_\-]{32,}={0,2}"', "Long token-like string"),
        (r'"https?://[^@"/\s]+:[^@"\s]*@[^"]*"', "URL with embedded credentials"),
        (
            r'"[A-Za-z0-9\-_]{20,}\.[A-Za-z0-9\-_]{20,}\.[A-Za-z0-9\-_]{20,}"',
            "JWT-like token",
        ),
    ]


def clean_secrets_from_content(content):
    """
    Replace the value of every string declaration with a YOUR_* placeholder,
    except names on NON_SECRET_STRING_NAMES and values that are already empty
    or placeholders. Then run the suspicious-pattern net over the result.

    Fails closed: a new string setting is blanked without anyone having to
    add a pattern for it.

    Raises:
        SystemExit: If something that looks like a secret survives.
    """

    def blank(match):
        name = match.group("name")
        if name in NON_SECRET_STRING_NAMES:
            return match.group(0)
        if _is_placeholder(match.group("value")):
            return match.group(0)
        return f'{match.group("head")}"{placeholder_for(name)}"'

    content = _DECLARATION.sub(blank, content)
    content = _DEFINE.sub(blank, content)

    validate_no_secrets_remain(content)
    return content


def validate_no_secrets_remain(content):
    """
    Check the cleaned content for anything that still looks like a secret,
    and for any string declaration whose value is not a placeholder.

    Raises:
        SystemExit: If potential secrets are found
    """
    placeholder_keywords = get_placeholder_keywords()
    potential_secrets = []

    for pattern, description in get_suspicious_patterns():
        for match in re.finditer(pattern, content):
            text = match.group(0)
            if any(word in text for word in placeholder_keywords):
                continue
            line = content.count("\n", 0, match.start()) + 1
            potential_secrets.append(f"{description} on line {line}")

    for regex in (_DECLARATION, _DEFINE):
        for match in regex.finditer(content):
            name = match.group("name")
            if name in NON_SECRET_STRING_NAMES:
                continue
            if not _is_placeholder(match.group("value")):
                potential_secrets.append(
                    f"String setting {name} still has a real value"
                )

    # Last net: any other string literal in code (not a comment, not an
    # #include) must be empty or a placeholder, unless its line declares an
    # allow-listed name. This catches shapes the declaration rule misses.
    code = re.sub(
        r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), content,
        flags=re.DOTALL,
    )
    for number, line in enumerate(code.split("\n"), start=1):
        line = re.sub(r"//.*$", "", line)
        if re.match(r"\s*#\s*include\b", line):
            continue
        if any(re.search(rf"\b{n}\b", line) for n in NON_SECRET_STRING_NAMES):
            continue
        for literal in re.findall(_LITERAL, line):
            if not _is_placeholder(literal):
                potential_secrets.append(
                    f"Unrecognised string value on line {number}"
                )

    if potential_secrets:
        print("POTENTIAL SECRETS DETECTED in cleaned content:")
        for secret in potential_secrets:
            print(f"   - {secret}")
        print("\nCleaning aborted. Nothing was written.")
        sys.exit(1)


def add_example_file_metadata(content):
    """
    Update file metadata and add instructions for .example files.

    Args:
        content (str): Configuration content

    Returns:
        str: Content with example file metadata and instructions
    """
    # Update file metadata
    content = content.replace(
        "@file device_config.h", "@file device_config.h.example"
    )
    content = content.replace(
        "@brief Configuration settings for",
        "@brief Configuration settings template for",
    )

    # Add instructions after the license section
    instructions = (
        " * INSTRUCTIONS: Copy this file to device_config.h and fill in "
        "your actual credentials.\n"
        " * The device_config.h file is gitignored to keep your secrets safe."
    )

    # Find the license section ending and add instructions
    # Remove any trailing empty comment lines before the closing */
    if " */\n" in content:
        parts = content.split(" */\n", 1)
        if len(parts) == 2:
            # Remove trailing empty comment lines from the first part
            first_part = parts[0].rstrip()
            if first_part.endswith(" *"):
                first_part = first_part[:-2].rstrip()
            content = (
                first_part + "\n *\n" + instructions + "\n */\n" + parts[1]
            )

    return content



def main(argv):
    """Command line use.

    clean_config.py clean IN OUT   write a cleaned copy of IN to OUT
    clean_config.py check FILE     exit 1 if FILE holds any real value
    """
    if len(argv) == 4 and argv[1] == "clean":
        with open(argv[2], "r", encoding="utf-8") as f:
            cleaned = clean_secrets_from_content(f.read())
        with open(argv[3], "w", encoding="utf-8") as f:
            f.write(cleaned)
        return 0
    if len(argv) == 3 and argv[1] == "check":
        with open(argv[2], "r", encoding="utf-8") as f:
            content = f.read()
        if clean_secrets_from_content(content) != content:
            print(f"{argv[2]} contains values that are not placeholders")
            return 1
        print(f"{argv[2]} is clean")
        return 0
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))

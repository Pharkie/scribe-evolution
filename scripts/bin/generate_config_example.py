#!/usr/bin/env python3
"""
Regenerate src/config/device_config.h.example from device_config.h.

Run by hand (npm run config:example) when you add or change a setting and
want the public template to follow. It is NOT run by builds: a build must not
rewrite a tracked file from your private config.

Every string value is replaced by a YOUR_* placeholder (see
scripts/lib/config_cleaner.py). If anything that looks like a secret is left
the script stops and writes nothing.
"""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
# pylint: disable=wrong-import-position
from lib.config_cleaner import (
    add_example_file_metadata,
    clean_secrets_from_content,
)


def main():
    config_path = os.path.join(ROOT, "src/config/device_config.h")
    example_path = os.path.join(ROOT, "src/config/device_config.h.example")

    if not os.path.exists(config_path):
        print(f"Error: {config_path} not found")
        return 1

    with open(config_path, "r", encoding="utf-8") as f:
        content = f.read()

    content = add_example_file_metadata(clean_secrets_from_content(content))

    with open(example_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"Generated {example_path} from {config_path}")
    print("Review the diff before committing it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

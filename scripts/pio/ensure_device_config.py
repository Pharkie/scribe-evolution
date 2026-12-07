#!/usr/bin/env python3
"""
Pre-build script: make sure src/config/device_config.h exists.

A fresh clone has only device_config.h.example. Copy it so the first build
compiles (with placeholder credentials) instead of failing on a missing
include. An existing device_config.h is never touched, and nothing tracked
is ever rewritten.
"""

import os
import shutil

Import("env")  # type: ignore # pylint: disable=undefined-variable

project_dir = env.subst("$PROJECT_DIR")  # type: ignore # pylint: disable=undefined-variable
config_path = os.path.join(project_dir, "src/config/device_config.h")
example_path = config_path + ".example"

if not os.path.exists(config_path):
    if not os.path.exists(example_path):
        raise SystemExit(f"Neither {config_path} nor {example_path} exists")
    shutil.copyfile(example_path, config_path)
    print(f"Created {config_path} from the example. Edit it and add your settings.")

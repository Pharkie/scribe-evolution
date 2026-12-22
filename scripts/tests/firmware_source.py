"""Compile pieces of the firmware's own source text on the computer, so a host
test runs the code the board runs and nothing is copied by hand."""
from pathlib import Path
import os
import subprocess

repo = Path(__file__).resolve().parents[2]


def between(path, start, end):
    text = (repo / path).read_text()
    first = text.index(start)
    return text[first:text.index(end, first)] if end else text[first:]


def arduinojson():
    if "ARDUINOJSON_INCLUDE" in os.environ:
        return os.environ["ARDUINOJSON_INCLUDE"]
    found = sorted(repo.glob(".pio/libdeps/*/ArduinoJson/src"))
    assert found, "ArduinoJson not found: run a build, or set ARDUINOJSON_INCLUDE"
    return str(found[0])


def run(name, source, temp, *options):
    cpp = temp / (name + ".cpp")
    cpp.write_text(source)
    subprocess.check_call(["c++", "-std=c++17", "-Wall", "-Werror", *options, "-I", arduinojson(),
                           str(cpp), "-o", str(temp / name)])
    subprocess.check_call([str(temp / name)])

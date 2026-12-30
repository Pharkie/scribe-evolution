"""
The partition table, read for the upload settings and the release script.
"""

import csv
import os

FLASH_SECTOR = 0x1000


def read_partitions(csv_path):
    """Return the partition table as a list of dicts, in file order."""
    rows = []
    with open(csv_path, "r", encoding="utf-8") as f:
        for row in csv.reader(f):
            if not row or row[0].strip().startswith("#"):
                continue
            row = [c.strip() for c in row]
            if len(row) < 5:
                raise ValueError(f"Bad partition row in {csv_path}: {row}")
            rows.append(
                {
                    "name": row[0],
                    "type": row[1],
                    "subtype": row[2],
                    "offset": int(row[3], 0),
                    "size": int(row[4], 0),
                }
            )
    if not rows:
        raise ValueError(f"No partitions found in {csv_path}")
    return rows


def data_partition(rows, subtype):
    """The one data partition of this subtype ("nvs", "ota")."""
    found = [r for r in rows if r["type"] == "data" and r["subtype"] == subtype]
    if len(found) != 1:
        raise ValueError(
            f"Partition table needs exactly one data/{subtype} partition, "
            f"found {len(found)}"
        )
    return found[0]


def nvs_overlaps(rows, images):
    """Which flashed images would write over the saved settings (NVS).

    `images` is a list of (offset, path). Flash is erased by whole 4 KB
    sectors, so each image covers its size rounded up to one. Returns one
    message per offending image.
    """
    nvs = data_partition(rows, "nvs")
    nvs_end = nvs["offset"] + nvs["size"]
    problems = []
    for offset, path in images:
        size = os.path.getsize(path)
        start = offset - offset % FLASH_SECTOR
        end = -(-(offset + size) // FLASH_SECTOR) * FLASH_SECTOR
        if start < nvs_end and end > nvs["offset"]:
            problems.append(
                f"{os.path.basename(path)} at {hex(offset)} ({size} bytes) "
                f"overwrites the nvs partition "
                f"({hex(nvs['offset'])}-{hex(nvs_end - 1)})"
            )
    return problems

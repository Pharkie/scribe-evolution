# SPDX-License-Identifier: CC-BY-NC-SA-4.0
from pathlib import Path
import runpy

report = runpy.run_path(str(Path(__file__).resolve().parents[1] / "dtr_report.py"))["report"]
sample = """DTR,0,1,start
DTR,1000,0,edge
DTR,2000,0,tx_end
DTR,240000,1,edge
DTR,30000000,1,end
DTRTRACE complete"""
assert "240.000,1,edge,238.000,-60.000" in report(sample, 300000)
assert "0.000,1,start,," in report(sample.replace("DTR,2000,0,tx_end", ""))
for invalid in [sample[:-1], sample + "\nDTRTRACE INVALID overflow", sample.replace("1000", "3000"),
                sample.replace("240000,1", "240000,0"), sample.replace("DTR,1000,0,edge", "")]:
    try:
        report(invalid)
    except ValueError:
        continue
    raise AssertionError(invalid)

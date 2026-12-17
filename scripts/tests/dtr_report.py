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

# The paired unit printed both slips with no change of level. Preserve
# unknown paper-stop timing and the observed UART drain markers.
fixtures = Path(__file__).parent / "fixtures" / "a4l"
for name, duration in (("short", "346.131"), ("long", "590.202")):
    rows = report((fixtures / (name + ".txt")).read_text()).splitlines()[1:]
    assert [r.split(",")[2] for r in rows] == ["start", "tx_start", "tx_end", "end"]
    assert all(r.split(",")[1] == "0" and r.endswith(",") for r in rows)
    assert rows[1].endswith(f",tx_start,-{duration},")
    assert rows[2].endswith(",tx_end,0.000,")

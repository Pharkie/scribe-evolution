"""Check the measured XH wire rise during plate insertion (scb-k09).

Run with enclosure/py enclosure/lead_fit.py. The test covers the full footprint
above each mated housing. The normal build checks the routes beyond the plugs.
"""
import model as m

XH_MEASURED = 2.7  # mm above housing, Adam's minimum on a loose lead, 13 Dec 2026
XH_ALLOWANCE = 3.0  # mm reserved, including 0.3 for variation in the bend


def check():
    plate = m.plate()[0]
    poses = [(0, plate)] + [(d, m.plate_tilt(plate, d)) for d in (1, 3, 5, 7, 9, 10)]
    failures = []
    for ref, (_, top) in m.mated_plugs().items():
        if m.PLUGS[ref][0] != "XH":
            continue
        x, y, _, X, Y, _ = m.pcb_box(ref)
        zone = m.Box(X - x, Y - y, XH_ALLOWANCE).moved(
            m.Pos((x + X) / 2, (y + Y) / 2, top + XH_ALLOWANCE / 2))
        gap, angle = min((zone.distance_to(p), d) for d, p in poses)
        room = m.PLATE_BOT - top
        print(f"{ref}  {room:.2f} mm to plate plane, {gap:.2f} mm clear of "
              f"{XH_ALLOWANCE:.2f} mm envelope at worst ({angle} degrees)")
        # The 0.3 mm reserve is already part of the envelope. Keep the normal
        # lead clearance against the measured rise as a separate condition.
        if gap < 1e-6 or room - XH_MEASURED < m.LEAD_GAP:
            failures.append(ref)
    if failures:
        raise SystemExit("Check wire rise at " + ", ".join(failures))


if __name__ == "__main__":
    check()

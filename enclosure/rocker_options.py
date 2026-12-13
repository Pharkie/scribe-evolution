"""Fast exterior comparison. Supply matching cached base and lid BREP paths."""
import json
import sys
from build123d import Box, Compound, Pos, export_gltf, import_brep
import foot_switch as foot
from foot_switch import OUT, P, m


def put(name, kids):
    folder = OUT/name
    folder.mkdir(exist_ok=True, parents=True)
    export_gltf(Compound(children=kids, label='Scribe Evolution'),
                str(folder/'assembly.glb'), binary=True)
    (folder/'viewer.json').write_text(json.dumps(dict(
        title=name, rotate_z=180, floor_z=-2.5)))


def main(base_path, lid_path):
    base = m.named(import_brep(base_path), 'Base', 'white')
    lid = m.named(import_brep(lid_path), 'Lid', 'white')
    group = [base, lid, *m.caps()] + [p for p in m.ref_pcb()
             if p.label.startswith(('PCB RevA J1 ', 'PCB RevA J12 '))]
    stem = m.stem_plain(False)[0]
    study = m.named((stem+foot.seat())-foot.cavity(), 'Stem', 'white')
    put('context', group+[study, *foot.switch()])
    # Trial values are local to this standalone process.
    P.ROCKER_TURNED = False
    P.ROCKER_FLOOR_AT = (0, -25)
    P.ROCKER_POD = 1.5
    b, f = m.head_rocker()
    # Extend the rear wall to the curved shell and continue the clip
    # relief up through the existing 45 degree internal roof.
    x,y,z = m.rocker_at()
    w,h = foot.U+2*P.ROCKER_CLIP_ROOM, foot.V+2*P.ROCKER_CLIP_ROOM
    t = P.ROCKER_POD_WALL
    pod = m.rocker_pod()+Box(w+2*t,h/2+t,10).moved(Pos(x,y-h/4-t/2,z+5))
    cut = m.head_rocker_cuts()+Box(w,h,12).moved(Pos(x,y,z+foot.T+6))
    for item in [b,f,pod]:
        print('stem gap', m.clearance(stem,item.moved(m.TILT)),flush=True)
    for name,part in [('printer',m.printer_solid()),('sleeve',m.sleeve_solid()),
                      ('ribs',m.snap_ribs()),('guide',m.hairpin_guide()[0]),
                      ('lid',m.head_lid_local()),('channel',m.head_channel())]:
        print(name,'body gap',m.clearance(part,b),'cut overlap',m.vol(part&cut),flush=True)
    shell = m.head_outer()-m.head_inside()-m.head_opening()
    (cx,cy,cz),(width,d,height) = m.head_box()
    pw,ph,pz = m.head_port()
    shell -= Box(pw,20,ph).moved(Pos(0,cy+d/2,pz))
    group += m.ref_printer()+[m.named(m.head_lid_local().moved(m.TILT),'Head lid','white')]
    def head(s):
        return m.named(s.moved(m.TILT),'Head','white')
    put('overall',group+[study,*foot.switch(),head(shell)])
    rear = (shell+pod)-m.head_inside()-cut
    print('rear shell valid, body overlap',rear.is_valid,m.vol(rear&b),flush=True)
    put('rear_head',group+[stem,head(rear),m.named(f.moved(m.TILT),'Rocker','comp')])


if __name__ == '__main__':
    main(*sys.argv[1:])

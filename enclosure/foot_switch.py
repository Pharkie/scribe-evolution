"""scb-g6k9. Local fit study, independent of the production export.
Run enclosure/py enclosure/foot_switch.py. No board rebuild or slicing.
"""
import json
from build123d import (Axis, Box, Cone, Compound, Cylinder, Plane, Pos, Rot,
                       RectangleRounded, export_gltf, extrude, fillet)
import model as m
from model import P

OUT = m.OUT / 'foot_switch'
Y, Z = P.FOOT_SWITCH_Y, P.FOOT_SWITCH_Z
W, H = P.ROCKER_BODY
T = P.ROCKER_PANEL
D = T + P.ROCKER_DEPTH
U, V = (a+b for a,b in zip(P.ROCKER_BODY,P.ROCKER_FIT))


def rounded(w,h,r,z0,z1,y=Y):
    return extrude(Plane.XY * RectangleRounded(w,h,r),z1-z0).moved(Pos(0,y,z0))


def switch():
    body = Box(W,H,D).moved(Pos(0,Y,Z-D/2))
    # Illustrative paddle inside the nominal bezel height.
    frame = rounded(*P.ROCKER_BEZEL,1.1,Z,Z+1)
    paddle = rounded(12,8,.7,-.75,.75,0).moved(Pos(0,Y,Z+1.55)*Rot(0,6,0))
    pad = frame+paddle
    return [m.named(body,'Switch body and terminals','comp'),m.named(pad,'Rocker face','comp')]


def seat():
    # Work only in the back half. Preserve the plate socket, seam and neck bore.
    low = m.POLE_TOP-0.5
    platform = rounded(P.FOOT_SWITCH_W,16.25,4.6,low,Z,-16.125)
    platform = fillet(platform.edges().group_by(Axis.Z)[-1],1.05)
    # Pull the bottom corners back within the original skirt at key height.
    platform &= Cone(P.POLE_R-.5,P.POLE_R-.5+Z-low,Z-low).moved(Pos(0,0,(Z+low)/2))
    return platform - Cylinder(P.CABLE_BORE/2,Z-low+4).moved(Pos(0,0,(Z+low)/2))


def cavity():
    hole = Box(U,V,T+2).moved(Pos(0,Y,Z-T/2))
    c = P.ROCKER_CLIP_ROOM
    relief = rounded(U+2*c,V+2*c,2.2,Z-T-6,Z-T)
    well = rounded(W+1,H+.8,.55,Z-D-2.2,Z-T-4)
    return hole+relief+well


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    front, back=m.stem(split=True)
    body,pad=switch()
    pocket=cavity()
    socket=m.socket_cut(m.PLATE_TOP,P.STEM_SPIGOT_L,P.STEM_RELEASE[0])
    print('pocket to socket',m.clearance(pocket,socket),flush=True)
    route=[m.LEAD_ROUTES["J2"][1][-1],(6.1,.2,33),(5.7,-1,38),
           (5.7,-3.5,39.8),(6,-6,39.8),(8.45,-11.9,36.6),
           (8.45,-12,27),(7.5,-13,25.8),(4,-17,25.8),(4,-17,Z-D)]
    lead=m.named(m.tube(route,m.bundle_d(2)),'J2 trial route','led')
    chase=m.tube(route[2:-1],2.65)
    print('chase to socket',m.clearance(chase,socket),flush=True)
    back=m.named((back+seat())-pocket-chase,'Stem back with switch seat','white')
    print('back valid, solids',back.is_valid,len(back.solids()),flush=True)
    stem=[front,back]
    caps=m.caps()
    plug=m.named(m.spigot(m.PLATE_TOP,P.STEM_SPIGOT_L,back=P.STEM_RELEASE[0],collar=True),'Plate spigot','plate')
    led=m.named(m.led_stem_strip(),'Front LED strip','led')
    loom=m.named(m.bore_leads()[0][1],'Printer wires','comp')
    kids=stem+[body,pad,plug,led,loom,lead]
    for part in [front,back,plug,loom,led,body]:
        print('J2',part.label,round(m.clearance(lead,part),3),m.vol(lead&part),flush=True)
    def show(folder,objects):
        folder.mkdir(exist_ok=True,parents=True)
        export_gltf(Compound(children=objects,label='Lower stem'),str(folder/'assembly.glb'),binary=True)
        (folder/'viewer.json').write_text(json.dumps(dict(title="Lower stem study",rotate_z=180,
            floor_z=m.PLATE_TOP,storage_prefix="scribe-stem-study")))
    show(OUT,kids+caps)
    print('preview ready',flush=True)
    lower=Box(120,120,43).moved(Pos(0,0,m.PLATE_TOP+21))
    detail=[m.named(s & lower,s.label,'white') for s in stem]+[body,pad]+caps
    show(OUT/'detail',detail)
    show(OUT/'section',detail[:4]+[plug,lead])
    print('detail ready',flush=True)
    for part in [front,back,plug,loom,led]:
        print(part.label, 'body gap',round(m.clearance(body,part),3),'overlap',m.vol(body&part),
              'pad overlap',m.vol(pad&part),flush=True)
    housing=seat()
    for travel in (0,1,2,3):
        print('cap gap',travel,min(m.clearance(housing,cap.moved(Pos(0,0,-travel))) for cap in caps),flush=True)


if __name__=='__main__':
    main()

"""Small front-down fit coupon for the rear rocker. Run with enclosure/py."""
import trimesh
from build123d import Box, Pos, Rot, export_stl
import model as m
import slicecheck


def export_fit(body):
    # Keep the floor, seat, clip pocket and rear curvature at full scale.
    # Stop behind the socket so the bed edge is a straight strip of floor.
    crop = Box(40, 25, 28).moved(Pos(0, -27.5, m.HEAD_Z0+10))
    part = m.laid((body & crop).moved(Rot(-90, 0, 0)))
    if not part.is_valid or len(part.solids()) != 1:
        raise ValueError("Rear rocker coupon must be a single valid solid")
    folder = m.OUT / 'rear_rocker'
    folder.mkdir(parents=True, exist_ok=True)
    stl = folder / 'rocker_fit.stl'
    three = stl.with_suffix('.3mf')
    tol, angle = m.P.PRINT_MESH
    m.mesh_afresh(part, tol, angle)
    export_stl(part, str(stl), tolerance=tol, angular_tolerance=angle)
    mesh = trimesh.load(str(stl))
    if not mesh.is_volume:
        raise ValueError("Open rocker mesh")
    mesh.export(str(three))
    tris = m.mesh_triangles(stl)
    issues = slicecheck.check_object([tris]) + slicecheck.thin_walls(tris)
    if issues:
        raise ValueError(issues[:3])
    zs = [part.bounding_box().size.Z * f for f in (.25,.5,.75)]
    for name, worst, at in m.print_file_true(part, [stl, three], zs):
        print(name, worst, at)
        if worst > m.P.PRINT_TRUE:
            raise ValueError("Section outside print tolerance")
    print("Fit coupon", mesh.extents, "volume mm3", mesh.volume)


if __name__ == '__main__':
    export_fit(m.head_local()[0])

"""Sets a mesh's UVs to the scale the fabrics expect. Run inside Blender.

    import sys; sys.path.append("blender/props/materials_fabric")
    import fabric_uv
    fabric_uv.fit_uvs(obj)               # 1 UV unit becomes 0.5 m, whatever the unwrap's scale was
    fabric_uv.fit_uvs(obj, turn=90)      # and turn the cloth, so V follows its length
"""
import math

import numpy as np


def fit_uvs(obj, tile=0.5, turn=0.0, layer=None):
    me = obj.data
    uv = me.uv_layers[layer] if layer else me.uv_layers.active
    me.calc_loop_triangles()
    tri = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("loops", tri)
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    u = np.empty(len(me.loops) * 2, np.float32)
    uv.data.foreach_get("uv", u)
    co, u, tri = co.reshape(-1, 3) * np.array(obj.scale), u.reshape(-1, 2), tri.reshape(-1, 3)
    p, q = co[lv[tri]], u[tri]
    area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() / 2
    a, b = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
    flat = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() / 2
    k = math.sqrt(area / max(flat, 1e-12)) / tile
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    u = (u @ np.array([[c, s], [-s, c]], np.float32)) * k
    uv.data.foreach_set("uv", u.astype(np.float32).ravel())
    me.update()
    return k

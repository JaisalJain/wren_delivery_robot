"""Points for other nodes, as a point cloud."""
import numpy as np
from sensor_msgs.msg import PointCloud2, PointField


def cloud(points, frame, stamp):
    """points: n x 3, in metres."""
    points = np.asarray(points, np.float32).reshape(-1, 3)
    out = PointCloud2(height=1, width=len(points), point_step=12, row_step=12 * len(points), is_dense=True, data=points.tobytes())
    out.fields = [PointField(name=n, offset=4 * i, datatype=PointField.FLOAT32, count=1) for i, n in enumerate("xyz")]
    out.header.frame_id, out.header.stamp = frame, stamp
    return out

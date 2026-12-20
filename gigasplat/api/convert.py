"""Pose and quaternion conversion, the only place that touches Atlas order (spec §3, D18).

Internally a camera is a c2w 4×4 with local axes ``rub`` (looks −Z, up +Y) and splat quaternions are w x y z.
Atlas sends ``CoordinateFrame{position, quaternion [x, y, z, w], coordinateSystem}``. We send ``rub``; an ``rdf`` pose
read back becomes ``rub`` by ``c2w · diag(1, −1, −1, 1)`` (the flag names camera axes only, the world stays Y-up).
"""
from __future__ import annotations

import numpy as np

from gigasplat.api.models import (CoordinateFrame, OrientedBoundingBox, PinholeCamera, PinholeCameraIntrinsics)
from gigasplat.geometry.camera import Camera
from gigasplat.geometry.normals import matrix_to_quat_wxyz, quat_wxyz_to_matrix

RDF_TO_RUB = np.diag([1.0, -1.0, -1.0, 1.0])


def wxyz_to_xyzw(q) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    return q[..., [1, 2, 3, 0]]


def xyzw_to_wxyz(q) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    return q[..., [3, 0, 1, 2]]


def matrix_to_xyzw(r) -> np.ndarray:
    """3×3 rotation -> unit quaternion x y z w with w >= 0."""
    return wxyz_to_xyzw(matrix_to_quat_wxyz(np.asarray(r, np.float64))[0])


def xyzw_to_matrix(q) -> np.ndarray:
    return quat_wxyz_to_matrix(xyzw_to_wxyz(q))[0]


def c2w_to_frame(c2w) -> CoordinateFrame:
    c2w = np.asarray(c2w, np.float64)
    q = matrix_to_xyzw(c2w[:3, :3])
    return CoordinateFrame(position=tuple(float(x) for x in c2w[:3, 3]), quaternion=tuple(float(x) for x in q),
                           coordinateSystem="rub")


def frame_to_c2w(frame: CoordinateFrame | dict) -> np.ndarray:
    """A pose from Atlas -> internal ``rub`` c2w."""
    if isinstance(frame, dict):
        frame = CoordinateFrame.model_validate(frame)
    c2w = np.eye(4)
    c2w[:3, :3] = xyzw_to_matrix(frame.quaternion)
    c2w[:3, 3] = frame.position
    if frame.coordinateSystem == "rdf":
        c2w = c2w @ RDF_TO_RUB
    return c2w


def camera_to_pinhole(cam: Camera) -> PinholeCamera:
    return PinholeCamera(extrinsics=c2w_to_frame(cam.c2w),
                         intrinsics=PinholeCameraIntrinsics(fx=float(cam.fx), fy=float(cam.fy), cx=float(cam.cx),
                                                            cy=float(cam.cy), width=int(cam.width),
                                                            height=int(cam.height)))


def pinhole_to_camera(pc: PinholeCamera | dict, id: str = "L0-00000", level: int = 0) -> Camera:
    if isinstance(pc, dict):
        pc = PinholeCamera.model_validate(pc)
    k = pc.intrinsics
    return Camera(id, level, frame_to_c2w(pc.extrinsics), k.fx, k.fy, k.cx, k.cy, k.width, k.height)


def box_to_roi(box) -> OrientedBoundingBox:
    """``plan.chunks.Box`` -> ``OrientedBoundingBox`` (centre, rotation x y z w, half extents; world units, U7)."""
    return OrientedBoundingBox.model_validate(box.to_roi())


def roi_contains(roi: OrientedBoundingBox | dict, points) -> np.ndarray:
    """Bool per point: inside the oriented box (faces inclusive)."""
    if isinstance(roi, dict):
        roi = OrientedBoundingBox.model_validate(roi)
    c2w = frame_to_c2w(roi.frame)
    local = (np.asarray(points, np.float64) - c2w[:3, 3]) @ c2w[:3, :3]
    return np.all(np.abs(local) <= np.asarray(roi.halfExtents) + 1e-9, axis=1)

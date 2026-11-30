"""Checks for scripts/shrink_avatar.py and the interviewer avatar it produced."""

import importlib.util
import io
import json

import numpy as np
from PIL import Image

from conftest import ROOT

spec = importlib.util.spec_from_file_location("shrink_avatar", ROOT / "scripts" / "shrink_avatar.py")
shrink_avatar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shrink_avatar)

AVATAR = ROOT / "meet" / "public" / "avatars" / "interviewer.glb"


def _tiny_avatar():
    """One mesh of four vertices, one blend shape that moves a single vertex, one big texture."""
    positions = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], np.float32)
    move = np.zeros((4, 3), np.float32)
    move[2] = [0, 0, 0.01]
    normals = np.full((4, 3), 0.1, np.float32)
    picture = io.BytesIO()
    Image.new("RGB", (2048, 64), (200, 120, 90)).save(picture, "PNG")
    blobs = [positions.tobytes(), move.tobytes(), normals.tobytes(), picture.getvalue()]
    views, binary = [], b""
    for blob in blobs:
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(blob)})
        binary += blob + b"\0" * (-len(blob) % 4)

    def vec3(view):
        return {"bufferView": view, "componentType": 5126, "count": 4, "type": "VEC3"}

    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": [vec3(0), {**vec3(1), "min": [0, 0, 0], "max": [0, 0, 0.01]}, vec3(2)],
        "meshes": [
            {
                "name": "face",
                "primitives": [{"attributes": {"POSITION": 0}, "targets": [{"POSITION": 1, "NORMAL": 2}]}],
                "extras": {"targetNames": ["jawOpen"]},
            }
        ],
        "images": [{"bufferView": 3, "mimeType": "image/png"}],
    }
    return shrink_avatar.write_glb(gltf, binary), move


def test_blend_shapes_keep_only_the_vertices_they_move():
    data, move = _tiny_avatar()
    gltf, binary = shrink_avatar.read_glb(shrink_avatar.shrink(data))
    target = gltf["meshes"][0]["primitives"][0]["targets"][0]
    assert set(target) == {"POSITION"}
    accessor = gltf["accessors"][target["POSITION"]]
    assert "bufferView" not in accessor
    assert accessor["sparse"]["count"] == 1
    decoded = shrink_avatar.read_accessor(gltf, binary, target["POSITION"])
    assert np.array_equal(decoded, move)


def test_blend_shape_normals_stay_when_asked():
    data, _ = _tiny_avatar()
    gltf, _ = shrink_avatar.read_glb(shrink_avatar.shrink(data, morph_normals=True))
    assert set(gltf["meshes"][0]["primitives"][0]["targets"][0]) == {"POSITION", "NORMAL"}


def test_large_opaque_textures_become_smaller_jpegs():
    data, _ = _tiny_avatar()
    gltf, binary = shrink_avatar.read_glb(shrink_avatar.shrink(data, max_size=1024))
    image = gltf["images"][0]
    view = gltf["bufferViews"][image["bufferView"]]
    start = view["byteOffset"]
    picture = Image.open(io.BytesIO(binary[start : start + view["byteLength"]]))
    assert image["mimeType"] == "image/jpeg"
    assert picture.size == (1024, 32)


def test_shrunk_file_is_a_valid_glb_with_every_view_inside_the_buffer():
    data, _ = _tiny_avatar()
    smaller = shrink_avatar.shrink(data)
    gltf, binary = shrink_avatar.read_glb(smaller)
    assert gltf["buffers"][0]["byteLength"] == len(binary)
    for view in gltf["bufferViews"]:
        assert view["byteOffset"] % 4 == 0
        assert view["byteOffset"] + view["byteLength"] <= len(binary)
    json.dumps(gltf)


def test_interviewer_avatar_is_small_and_keeps_the_lip_sync_shapes():
    data = AVATAR.read_bytes()
    assert len(data) < 15_000_000
    gltf, _ = shrink_avatar.read_glb(data)
    names = {name for mesh in gltf["meshes"] for name in mesh.get("extras", {}).get("targetNames", [])}
    # The room drives these two shapes from the interviewer's voice.
    assert {"jawOpen", "viseme_aa", "eyeBlinkLeft"} <= names
    assert (AVATAR.parent / "README.md").read_text(encoding="utf-8").count("CC0") >= 1

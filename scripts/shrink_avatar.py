"""Shrink a TalkingHead avatar GLB so the interview room can load it quickly.

    python scripts/shrink_avatar.py mpfb.glb meet/public/avatars/interviewer.glb

The rig, the meshes and every ARKit and Oculus viseme blend shape are kept, so
TalkingHead can still animate the face. Two things change.

* Textures wider than --max-size pixels are scaled down. Textures without
  transparency become JPEG, and the rest stay PNG.
* Morph targets are stored as sparse accessors that list only the vertices a
  blend shape visibly moves, ignoring shifts under a twentieth of a millimetre
  and tiny normal changes. Face shapes leave most of the body untouched, so
  this removes most of the geometry bytes. three.js GLTFLoader reads sparse
  accessors natively. Their normal deltas are dropped unless --morph-normals
  is given, which roughly halves the blend shape data while the face keeps the
  lighting of its resting pose.

Only the Python standard library, numpy and Pillow are needed, as listed in
scripts/requirements.txt.
"""

from __future__ import annotations

import argparse
import io
import json
import struct

import numpy as np
from PIL import Image

GLB_MAGIC = 0x46546C67
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
FLOAT = 5126
UNSIGNED_SHORT = 5123
UNSIGNED_INT = 5125
COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}


def read_glb(data: bytes):
    magic, version, _length = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC or version != 2:
        raise ValueError("not a glTF 2.0 binary file")
    offset, gltf, binary = 12, None, b""
    while offset < len(data):
        size, kind = struct.unpack_from("<II", data, offset)
        chunk = data[offset + 8 : offset + 8 + size]
        if kind == JSON_CHUNK:
            gltf = json.loads(chunk)
        elif kind == BIN_CHUNK:
            binary = bytes(chunk)
        offset += 8 + size
    return gltf, binary


def write_glb(gltf: dict, binary: bytes) -> bytes:
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    total = 12 + 8 + len(text) + 8 + len(binary)
    return (
        struct.pack("<III", GLB_MAGIC, 2, total)
        + struct.pack("<II", len(text), JSON_CHUNK)
        + text
        + struct.pack("<II", len(binary), BIN_CHUNK)
        + binary
    )


def read_accessor(gltf: dict, binary: bytes, index: int) -> np.ndarray:
    """Decode an accessor to a dense (count, components) array, sparse or not."""
    accessor = gltf["accessors"][index]
    width = COMPONENTS[accessor["type"]]
    dtype = DTYPES[accessor["componentType"]]
    count = accessor["count"]
    if "bufferView" in accessor:
        view = gltf["bufferViews"][accessor["bufferView"]]
        start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        item = np.dtype(dtype).itemsize * width
        stride = view.get("byteStride", item)
        raw = np.frombuffer(binary, np.uint8, count=(count - 1) * stride + item, offset=start)
        rows = np.lib.stride_tricks.as_strided(raw, (count, item), (stride, 1))
        values = np.ascontiguousarray(rows).view(dtype).reshape(count, width).copy()
    else:
        values = np.zeros((count, width), dtype)
    sparse = accessor.get("sparse")
    if sparse:
        idx_view = gltf["bufferViews"][sparse["indices"]["bufferView"]]
        idx_start = idx_view.get("byteOffset", 0) + sparse["indices"].get("byteOffset", 0)
        indices = np.frombuffer(
            binary, DTYPES[sparse["indices"]["componentType"]], sparse["count"], idx_start
        )
        val_view = gltf["bufferViews"][sparse["values"]["bufferView"]]
        val_start = val_view.get("byteOffset", 0) + sparse["values"].get("byteOffset", 0)
        values[indices] = np.frombuffer(binary, dtype, sparse["count"] * width, val_start).reshape(-1, width)
    return values


class BufferBuilder:
    def __init__(self):
        self.parts: list[bytes] = []
        self.size = 0
        self.views: list[dict] = []

    def add(self, data: bytes, **extra) -> int:
        pad = -self.size % 4
        if pad:
            self.parts.append(b"\0" * pad)
            self.size += pad
        self.views.append({"buffer": 0, "byteOffset": self.size, "byteLength": len(data), **extra})
        self.parts.append(data)
        self.size += len(data)
        return len(self.views) - 1

    def bytes(self) -> bytes:
        return b"".join(self.parts)


def encode_image(data: bytes, max_size: int) -> tuple[bytes, str]:
    image = Image.open(io.BytesIO(data))
    image.load()
    if max(image.size) > max_size:
        scale = max_size / max(image.size)
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    has_alpha = image.mode in ("RGBA", "LA") and image.getchannel("A").getextrema()[0] < 255
    out = io.BytesIO()
    if has_alpha:
        image.save(out, "PNG", optimize=True)
        return out.getvalue(), "image/png"
    image.convert("RGB").save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue(), "image/jpeg"


def compact_accessors(gltf: dict) -> None:
    """Drop accessors nothing refers to any more and renumber the rest."""
    used = set()
    for mesh in gltf.get("meshes", []):
        for primitive in mesh["primitives"]:
            used.update(primitive["attributes"].values())
            if "indices" in primitive:
                used.add(primitive["indices"])
            for target in primitive.get("targets", []):
                used.update(target.values())
    for skin in gltf.get("skins", []):
        if "inverseBindMatrices" in skin:
            used.add(skin["inverseBindMatrices"])
    for animation in gltf.get("animations", []):
        for sampler in animation["samplers"]:
            used.update((sampler["input"], sampler["output"]))
    order = sorted(used)
    new_index = {old: new for new, old in enumerate(order)}
    gltf["accessors"] = [gltf["accessors"][old] for old in order]
    for mesh in gltf.get("meshes", []):
        for primitive in mesh["primitives"]:
            primitive["attributes"] = {k: new_index[v] for k, v in primitive["attributes"].items()}
            if "indices" in primitive:
                primitive["indices"] = new_index[primitive["indices"]]
            if "targets" in primitive:
                primitive["targets"] = [
                    {k: new_index[v] for k, v in target.items()} for target in primitive["targets"]
                ]
    for skin in gltf.get("skins", []):
        if "inverseBindMatrices" in skin:
            skin["inverseBindMatrices"] = new_index[skin["inverseBindMatrices"]]
    for animation in gltf.get("animations", []):
        for sampler in animation["samplers"]:
            sampler["input"] = new_index[sampler["input"]]
            sampler["output"] = new_index[sampler["output"]]


def morph_accessors(gltf: dict) -> dict[int, str]:
    """Map each morph target accessor to its attribute name, such as POSITION."""
    found = {}
    for mesh in gltf.get("meshes", []):
        for primitive in mesh["primitives"]:
            for target in primitive.get("targets", []):
                for attribute, accessor in target.items():
                    found[accessor] = attribute
    return found


# Movements smaller than these are invisible at video call size. Positions are
# in metres, so 5e-5 is a twentieth of a millimetre. Normals are unit vectors.
THRESHOLDS = {"POSITION": 5e-5, "NORMAL": 5e-3, "TANGENT": 5e-3}


def drop_morph_normals(gltf: dict) -> None:
    """Remove NORMAL and TANGENT deltas, so morphs keep the base mesh lighting."""
    for mesh in gltf.get("meshes", []):
        for primitive in mesh["primitives"]:
            for target in primitive.get("targets", []):
                target.pop("NORMAL", None)
                target.pop("TANGENT", None)


def shrink(
    data: bytes,
    max_size: int = 1024,
    thresholds: dict | None = None,
    morph_normals: bool = False,
) -> bytes:
    thresholds = THRESHOLDS if thresholds is None else thresholds
    gltf, binary = read_glb(data)
    if not morph_normals:
        drop_morph_normals(gltf)
    compact_accessors(gltf)
    out = BufferBuilder()
    morphs = morph_accessors(gltf)
    old_views = gltf.get("bufferViews", [])
    view_map: dict[int, int] = {}

    def copy_view(index: int) -> int:
        if index not in view_map:
            view = old_views[index]
            start = view.get("byteOffset", 0)
            extra = {k: view[k] for k in ("byteStride", "target") if k in view}
            view_map[index] = out.add(binary[start : start + view["byteLength"]], **extra)
        return view_map[index]

    for number, accessor in enumerate(gltf.get("accessors", [])):
        if number in morphs and accessor["componentType"] == FLOAT:
            dense = read_accessor(gltf, binary, number)
            moved = np.nonzero(np.abs(dense).max(axis=1) > thresholds.get(morphs[number], 0.0))[0]
            index_type = UNSIGNED_SHORT if accessor["count"] <= 65535 else UNSIGNED_INT
            indices = moved.astype(DTYPES[index_type])
            values = np.ascontiguousarray(dense[moved], np.float32)
            accessor.pop("bufferView", None)
            accessor.pop("byteOffset", None)
            accessor.pop("sparse", None)
            if len(moved):
                accessor["sparse"] = {
                    "count": int(len(moved)),
                    "indices": {"bufferView": out.add(indices.tobytes()), "componentType": index_type},
                    "values": {"bufferView": out.add(values.tobytes())},
                }
            if "min" in accessor:
                accessor["min"] = dense.min(axis=0).tolist()
                accessor["max"] = dense.max(axis=0).tolist()
        else:
            if "bufferView" in accessor:
                accessor["bufferView"] = copy_view(accessor["bufferView"])
            sparse = accessor.get("sparse")
            if sparse:
                sparse["indices"]["bufferView"] = copy_view(sparse["indices"]["bufferView"])
                sparse["values"]["bufferView"] = copy_view(sparse["values"]["bufferView"])

    for image in gltf.get("images", []):
        if "bufferView" not in image:
            continue
        view = old_views[image["bufferView"]]
        start = view.get("byteOffset", 0)
        encoded, mime = encode_image(binary[start : start + view["byteLength"]], max_size)
        image["bufferView"] = out.add(encoded)
        image["mimeType"] = mime

    gltf["bufferViews"] = out.views
    packed = out.bytes()
    gltf["buffers"] = [{"byteLength": len(packed) + (-len(packed) % 4)}]
    return write_glb(gltf, packed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("--max-size", type=int, default=1024, help="longest texture side in pixels")
    parser.add_argument(
        "--morph-normals", action="store_true", help="keep the normal deltas of each blend shape"
    )
    args = parser.parse_args(argv)
    with open(args.source, "rb") as handle:
        data = handle.read()
    smaller = shrink(data, args.max_size, morph_normals=args.morph_normals)
    with open(args.target, "wb") as handle:
        handle.write(smaller)
    print(f"{args.source} {len(data) / 1e6:.1f} MB -> {args.target} {len(smaller) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Protobuf without the protobuf library: carve the schema out of the car's media library, encode/decode.

QtCar's libQtCarMediaV2 embeds the serialized FileDescriptorProtos of Tesla's media API
(tesla-media-api/v1/...). This module finds them in the user's own image at run time
(`carve()`), reads them (`Schema`) and converts messages between wire bytes and plain dicts
(`Schema.decode(name, bytes)`, `Schema.encode(name, dict)`). Nothing here is Tesla's text: the
descriptors are generated into an untracked folder (mediaserver/work/), never committed.

Dicts use the proto field names; a oneof shows up as the one field that is set; repeated fields
are lists, maps are dicts, bytes are bytes, enums are their names (numbers when unknown),
64-bit integers are ints.

  python3 pbschema.py carve LIBRARY OUTDIR         write OUTDIR/<name>.pb for every file
  python3 pbschema.py dump OUTDIR [MESSAGE]        print the schema as .proto-like text
  python3 pbschema.py decode OUTDIR MESSAGE FILE   decode a message (FILE or - = stdin) to JSON
"""
import json
import os
import re
import struct
import sys

# --- wire format ------------------------------------------------------------------------------


def read_varint(b, i):
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        s += 7
        if not c & 0x80:
            return r, i
        if s > 70:
            raise ValueError("varint too long")


def put_varint(v):
    if v < 0:
        v &= (1 << 64) - 1
    out = bytearray()
    while True:
        c = v & 0x7F
        v >>= 7
        if v:
            out.append(c | 0x80)
        else:
            out.append(c)
            return bytes(out)


def fields(b):
    """Yield (number, wiretype, value) of a serialized message; value is an int or bytes."""
    i, n = 0, len(b)
    while i < n:
        tag, i = read_varint(b, i)
        f, w = tag >> 3, tag & 7
        if w == 0:
            v, i = read_varint(b, i)
        elif w == 1:
            v, i = b[i:i + 8], i + 8
        elif w == 2:
            ln, i = read_varint(b, i)
            v, i = b[i:i + ln], i + ln
        elif w == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError("wire type %d" % w)
        if i > n:
            raise ValueError("truncated")
        yield f, w, v


# --- carving the descriptors out of a binary ----------------------------------------------------

DESC_RE = re.compile(rb"\x0a([\x10-\x7f])(tesla-media-api/[A-Za-z0-9_/\-]+\.proto)")


def _descriptor_end(b, start):
    """End of the FileDescriptorProto beginning at START: top-level fields 1..12 until something else."""
    i, n, seen = start, len(b), set()
    try:
        while i < n:
            tag, j = read_varint(b, i)
            f, w = tag >> 3, tag & 7
            if f < 1 or f > 12 or w not in (0, 2):
                break
            if (f in (1, 2, 8, 9, 12) and f in seen) or (f == 1 and i != start):
                break
            if w == 0:
                _, j = read_varint(b, j)
            else:
                ln, j = read_varint(b, j)
                j += ln
            if j > n:
                break
            seen.add(f)
            i = j
    except (ValueError, IndexError):
        pass
    return i


def carve(data):
    """{file name: serialized FileDescriptorProto} found in DATA (bytes)."""
    out = {}
    for m in DESC_RE.finditer(data):
        if m.group(1)[0] != len(m.group(2)):
            continue
        blob = data[m.start():_descriptor_end(data, m.start())]
        try:
            list(fields(blob))
        except ValueError:
            continue
        out[m.group(2).decode()] = blob
    return out


def save_carved(blobs, outdir):
    os.makedirs(outdir, exist_ok=True)
    for name, blob in blobs.items():
        with open(os.path.join(outdir, name.replace("/", "__") + ".pb"), "wb") as f:
            f.write(blob)


def load_carved(outdir):
    blobs = {}
    for fn in sorted(os.listdir(outdir)):
        if fn.endswith(".pb"):
            with open(os.path.join(outdir, fn), "rb") as f:
                blobs[fn[:-3].replace("__", "/")] = f.read()
    return blobs


# --- descriptors ----------------------------------------------------------------------------------

# FieldDescriptorProto.Type
T_DOUBLE, T_FLOAT, T_INT64, T_UINT64, T_INT32, T_FIXED64, T_FIXED32, T_BOOL, T_STRING, T_GROUP, \
    T_MESSAGE, T_BYTES, T_UINT32, T_ENUM, T_SFIXED32, T_SFIXED64, T_SINT32, T_SINT64 = range(1, 19)
TYPE_NAMES = {1: "double", 2: "float", 3: "int64", 4: "uint64", 5: "int32", 6: "fixed64", 7: "fixed32",
              8: "bool", 9: "string", 10: "group", 11: "message", 12: "bytes", 13: "uint32", 14: "enum",
              15: "sfixed32", 16: "sfixed64", 17: "sint32", 18: "sint64"}
PACKABLE = {T_DOUBLE, T_FLOAT, T_INT64, T_UINT64, T_INT32, T_FIXED64, T_FIXED32, T_BOOL, T_UINT32, T_ENUM,
            T_SFIXED32, T_SFIXED64, T_SINT32, T_SINT64}


class Field:
    def __init__(self, name, number, label, type_, type_name, oneof, packed, proto3_optional):
        self.name, self.number, self.label, self.type = name, number, label, type_
        self.type_name = type_name  # fully qualified, no leading dot
        self.oneof = oneof          # name of the oneof or None
        self.packed = packed
        self.proto3_optional = proto3_optional
        self.repeated = label == 3
        self.map = False            # set by Schema for map<k,v> fields


class Message:
    def __init__(self, full_name):
        self.full_name = full_name
        self.fields = []            # in declaration order
        self.by_number = {}
        self.by_name = {}
        self.oneofs = []
        self.map_entry = False
        self.nested = []            # full names, for dump
        self.enums = []
        self.file = ""

    def add(self, f):
        self.fields.append(f)
        self.by_number[f.number] = f
        self.by_name[f.name] = f


class Enum:
    def __init__(self, full_name):
        self.full_name = full_name
        self.values = []            # (name, number)
        self.by_name = {}
        self.by_number = {}


def _s(v):
    return v.decode("utf-8", "replace")


class Schema:
    def __init__(self, blobs=None):
        self.messages = {}
        self.enums = {}
        self.services = {}          # full name -> [(method, input, output)]
        self.files = {}             # file -> (package, dependencies)
        for name, blob in (blobs or {}).items():
            self.add_file(blob)
        self._well_known()
        self._link()

    def _well_known(self):
        """google/protobuf types the car's descriptors import (their files aren't in the library)."""
        def msg(name, *flds):
            m = Message(name)
            for fname, num, typ, tname in flds:
                m.add(Field(fname, num, 1, typ, tname, None, None, False))
            self.messages[name] = m
        msg("google.protobuf.Timestamp", ("seconds", 1, T_INT64, ""), ("nanos", 2, T_INT32, ""))
        msg("google.protobuf.Duration", ("seconds", 1, T_INT64, ""), ("nanos", 2, T_INT32, ""))
        msg("google.protobuf.Any", ("type_url", 1, T_STRING, ""), ("value", 2, T_BYTES, ""))
        msg("google.protobuf.Empty")

    # parsing
    def add_file(self, blob):
        name = pkg = ""
        deps = []
        msgs, enums, svcs = [], [], []
        for f, w, v in fields(blob):
            if f == 1:
                name = _s(v)
            elif f == 2:
                pkg = _s(v)
            elif f == 3:
                deps.append(_s(v))
            elif f == 4:
                msgs.append(v)
            elif f == 5:
                enums.append(v)
            elif f == 6:
                svcs.append(v)
        self.files[name] = (pkg, deps)
        for m in msgs:
            self._message(m, pkg, name)
        for e in enums:
            self._enum(e, pkg)
        for sv in svcs:
            sname, methods = "", []
            for f, w, v in fields(sv):
                if f == 1:
                    sname = _s(v)
                elif f == 2:
                    mn = inp = out = ""
                    for f2, w2, v2 in fields(v):
                        if f2 == 1:
                            mn = _s(v2)
                        elif f2 == 2:
                            inp = _s(v2).lstrip(".")
                        elif f2 == 3:
                            out = _s(v2).lstrip(".")
                    methods.append((mn, inp, out))
            self.services[(pkg + "." if pkg else "") + sname] = methods

    def _enum(self, blob, scope):
        name, vals = "", []
        for f, w, v in fields(blob):
            if f == 1:
                name = _s(v)
            elif f == 2:
                vn, num = "", 0
                for f2, w2, v2 in fields(v):
                    if f2 == 1:
                        vn = _s(v2)
                    elif f2 == 2:
                        num = v2 - (1 << 64) if v2 >= 1 << 63 else v2
                vals.append((vn, num))
        e = Enum((scope + "." if scope else "") + name)
        e.values = vals
        for n, num in vals:
            e.by_name[n] = num
            e.by_number.setdefault(num, n)
        self.enums[e.full_name] = e
        return e.full_name

    def _message(self, blob, scope, file):
        name, flds, nested, enums, oneofs, map_entry = "", [], [], [], [], False
        for f, w, v in fields(blob):
            if f == 1:
                name = _s(v)
            elif f == 2:
                flds.append(v)
            elif f == 3:
                nested.append(v)
            elif f == 4:
                enums.append(v)
            elif f == 7:
                for f2, w2, v2 in fields(v):
                    if f2 == 7:
                        map_entry = bool(v2)
            elif f == 8:
                for f2, w2, v2 in fields(v):
                    if f2 == 1:
                        oneofs.append(_s(v2))
        full = (scope + "." if scope else "") + name
        m = Message(full)
        m.file, m.map_entry, m.oneofs = file, map_entry, oneofs
        for fb in flds:
            nm = num = label = typ = oi = 0
            tn = ""
            packed = None
            p3o = False
            oi = None
            for f, w, v in fields(fb):
                if f == 1:
                    nm = _s(v)
                elif f == 3:
                    num = v
                elif f == 4:
                    label = v
                elif f == 5:
                    typ = v
                elif f == 6:
                    tn = _s(v).lstrip(".")
                elif f == 9:
                    oi = v
                elif f == 8:
                    for f2, w2, v2 in fields(v):
                        if f2 == 2:
                            packed = bool(v2)
                elif f == 17:
                    p3o = bool(v)
            on = oneofs[oi] if oi is not None and oi < len(oneofs) else None
            m.add(Field(nm, num, label, typ, tn, None if p3o else on, packed, p3o))
        for nb in nested:
            m.nested.append(self._message(nb, full, file))
        for eb in enums:
            m.enums.append(self._enum(eb, full))
        self.messages[full] = m
        return full

    def _link(self):
        for m in self.messages.values():
            for f in m.fields:
                if f.type == T_MESSAGE and f.repeated:
                    t = self.messages.get(f.type_name)
                    if t and t.map_entry:
                        f.map = True

    # --- decoding ---
    def decode(self, name, data):
        m = self.messages[name]
        out = {}
        for num, w, v in fields(data):
            f = m.by_number.get(num)
            if f is None:
                out.setdefault("_unknown", {}).setdefault(num, []).append(v)
                continue
            if f.repeated and w == 2 and f.type in PACKABLE:
                vals = self._packed(f, v)
            else:
                vals = [self._value(f, w, v)]
            if f.map:
                d = out.setdefault(f.name, {})
                for kv in vals:
                    d[kv.get("key")] = kv.get("value")
            elif f.repeated:
                out.setdefault(f.name, []).extend(vals)
            else:
                out[f.name] = vals[-1]
        return out

    def _packed(self, f, v):
        out, i = [], 0
        t = f.type
        while i < len(v):
            if t in (T_DOUBLE, T_FIXED64, T_SFIXED64):
                out.append(self._value(f, 1, v[i:i + 8]))
                i += 8
            elif t in (T_FLOAT, T_FIXED32, T_SFIXED32):
                out.append(self._value(f, 5, v[i:i + 4]))
                i += 4
            else:
                x, i = read_varint(v, i)
                out.append(self._value(f, 0, x))
        return out

    def _value(self, f, w, v):
        t = f.type
        if t == T_MESSAGE:
            return self.decode(f.type_name, v) if f.type_name in self.messages else {"_raw": v}
        if t == T_STRING:
            return _s(v)
        if t == T_BYTES:
            return bytes(v)
        if t == T_BOOL:
            return bool(v)
        if t == T_ENUM:
            e = self.enums.get(f.type_name)
            num = v - (1 << 64) if v >= 1 << 63 else v
            return (e.by_number.get(num, num) if e else num)
        if t in (T_INT32, T_INT64):
            return v - (1 << 64) if v >= 1 << 63 else v
        if t in (T_UINT32, T_UINT64):
            return v
        if t == T_SINT32 or t == T_SINT64:
            return (v >> 1) ^ -(v & 1)
        if t == T_DOUBLE:
            return struct.unpack("<d", v)[0]
        if t == T_FLOAT:
            return struct.unpack("<f", v)[0]
        if t == T_FIXED32:
            return struct.unpack("<I", v)[0]
        if t == T_FIXED64:
            return struct.unpack("<Q", v)[0]
        if t == T_SFIXED32:
            return struct.unpack("<i", v)[0]
        if t == T_SFIXED64:
            return struct.unpack("<q", v)[0]
        return v

    # --- encoding ---
    def encode(self, name, d):
        m = self.messages[name]
        out = bytearray()
        for key, val in d.items():
            if key == "_unknown":
                continue
            f = m.by_name.get(key)
            if f is None:
                raise KeyError("%s has no field %r" % (name, key))
            if val is None:
                continue
            if f.map:
                et = self.messages[f.type_name]
                for k, v in val.items():
                    out += self._field(f, self.encode(f.type_name, {"key": k, "value": v}), et)
            elif f.repeated:
                if f.type in PACKABLE and f.packed is not False and self._proto3(f):
                    body = b"".join(self._scalar(f, x) for x in val)
                    if body:
                        out += put_varint(f.number << 3 | 2) + put_varint(len(body)) + body
                else:
                    for x in val:
                        out += self._field(f, x)
            else:
                out += self._field(f, val)
        return bytes(out)

    def _proto3(self, f):
        return True  # the media API is proto3: repeated scalars are packed

    def _field(self, f, v, preencoded=None):
        t = f.type
        if t == T_MESSAGE:
            body = v if preencoded is not None else self.encode(f.type_name, v)
            return put_varint(f.number << 3 | 2) + put_varint(len(body)) + body
        if t in (T_STRING, T_BYTES):
            body = v.encode() if isinstance(v, str) else bytes(v)
            return put_varint(f.number << 3 | 2) + put_varint(len(body)) + body
        wt = 1 if t in (T_DOUBLE, T_FIXED64, T_SFIXED64) else 5 if t in (T_FLOAT, T_FIXED32, T_SFIXED32) else 0
        return put_varint(f.number << 3 | wt) + self._scalar(f, v)

    def _scalar(self, f, v):
        t = f.type
        if t == T_BOOL:
            return put_varint(1 if v else 0)
        if t == T_ENUM:
            e = self.enums[f.type_name]
            if isinstance(v, str):
                v = e.by_name[v]
            return put_varint(v)
        if t in (T_INT32, T_INT64, T_UINT32, T_UINT64):
            return put_varint(int(v))
        if t == T_SINT32 or t == T_SINT64:
            v = int(v)
            return put_varint((v << 1) ^ (v >> 63))
        if t == T_DOUBLE:
            return struct.pack("<d", v)
        if t == T_FLOAT:
            return struct.pack("<f", v)
        if t == T_FIXED32:
            return struct.pack("<I", v)
        if t == T_FIXED64:
            return struct.pack("<Q", v)
        if t == T_SFIXED32:
            return struct.pack("<i", v)
        if t == T_SFIXED64:
            return struct.pack("<q", v)
        raise ValueError("type %d" % t)

    # --- listing ---
    def dump(self, only=None):
        lines = []
        for fn in sorted(self.files):
            pkg, deps = self.files[fn]
            lines += ["// " + fn, "package %s;" % pkg] + ["import %s;" % d for d in deps] + [""]
            top = [m for m in self.messages.values() if m.file == fn and m.full_name.count(".") == pkg.count(".") + 1]
            for m in top:
                self._dump_msg(m, 0, lines)
            for e in self.enums.values():
                if e.full_name.count(".") == pkg.count(".") + 1 and e.full_name.startswith(pkg + "."):
                    self._dump_enum(e, 0, lines)
            for sn, methods in self.services.items():
                if sn.startswith(pkg + ".") and sn.count(".") == pkg.count(".") + 1:
                    lines.append("service %s {" % sn.rsplit(".", 1)[1])
                    for mn, i, o in methods:
                        lines.append("  rpc %s(%s) returns (%s);" % (mn, i, o))
                    lines.append("}")
            lines.append("")
        text = "\n".join(lines)
        return text

    def _dump_enum(self, e, ind, lines):
        p = "  " * ind
        lines.append("%senum %s {" % (p, e.full_name.rsplit(".", 1)[1]))
        for n, num in e.values:
            lines.append("%s  %s = %d;" % (p, n, num))
        lines.append(p + "}")

    def _dump_msg(self, m, ind, lines):
        p = "  " * ind
        lines.append("%smessage %s {" % (p, m.full_name.rsplit(".", 1)[1]))
        for n in m.nested:
            nm = self.messages[n]
            if not nm.map_entry:
                self._dump_msg(nm, ind + 1, lines)
        for en in m.enums:
            self._dump_enum(self.enums[en], ind + 1, lines)
        cur = None
        for f in m.fields:
            if f.oneof != cur:
                if cur:
                    lines.append(p + "  }")
                cur = f.oneof
                if cur:
                    lines.append("%s  oneof %s {" % (p, cur))
            if f.map:
                et = self.messages[f.type_name]
                k, v = et.by_name["key"], et.by_name["value"]
                ty = "map<%s, %s>" % (self._tname(k), self._tname(v))
            else:
                ty = ("repeated " if f.repeated else "optional " if f.proto3_optional else "") + self._tname(f)
            lines.append("%s  %s%s %s = %d;" % (p, "  " if cur else "", ty, f.name, f.number))
        if cur:
            lines.append(p + "  }")
        lines.append(p + "}")

    def _tname(self, f):
        if f.type in (T_MESSAGE, T_ENUM):
            return f.type_name
        return TYPE_NAMES[f.type]


def main(argv):
    if len(argv) >= 4 and argv[1] == "carve":
        with open(argv[2], "rb") as f:
            blobs = carve(f.read())
        save_carved(blobs, argv[3])
        print("%d descriptors in %s" % (len(blobs), argv[3]))
    elif len(argv) >= 3 and argv[1] == "dump":
        print(Schema(load_carved(argv[2])).dump())
    elif len(argv) >= 5 and argv[1] == "decode":
        s = Schema(load_carved(argv[2]))
        data = sys.stdin.buffer.read() if argv[4] == "-" else open(argv[4], "rb").read()

        def conv(x):
            return x.hex() if isinstance(x, bytes) else x
        print(json.dumps(s.decode(argv[3], data), indent=1, default=conv))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

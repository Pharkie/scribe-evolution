"""Dependency keys for Scribe shapes and successful geometry checks.

The CAD modules use unique definition names, direct imports and P.NAME
parameter reads. Follow those definitions, including local imports used
to break cycles. Index a source snapshot once per CLI invocation.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import os
import sys
import symtable
from functools import cache, wraps
from pathlib import Path

import build123d
import nanocct
import params as P

ROOT = Path(__file__).parent


def _globals(table):
    names = {s.get_name() for s in table.get_symbols() if s.is_global() and s.is_referenced()}
    for child in table.get_children():
        names.update(_globals(child))
    return names


@cache
def _index():
    definitions = {}
    for path in [ROOT / "model.py", *sorted(ROOT.glob("cad_*.py"))]:
        if path.name == "cad_cache.py":
            continue
        source = path.read_text()
        lines = source.splitlines(keepends=True)
        for node in ast.parse(source).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [v.id for t in targets for v in ast.walk(t) if isinstance(v, ast.Name)]
            else:
                continue
            start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
            code = "".join(lines[start - 1:node.end_lineno])
            reads = _globals(symtable.symtable(code, path.name, "exec"))
            # Local imports break cycles between adjacent parts. Their
            # bindings are local in symtable but still read CAD definitions.
            reads.update(a.name for v in ast.walk(node) if isinstance(v, ast.ImportFrom)
                         and v.module and v.module.startswith("cad_") for a in v.names)
            params = {v.attr for v in ast.walk(node) if isinstance(v, ast.Attribute)
                      and isinstance(v.value, ast.Name) and v.value.id == "P"}
            modules = {a.name for v in ast.walk(node) if isinstance(v, ast.Import) for a in v.names}
            modules.update(v.module for v in ast.walk(node) if isinstance(v, ast.ImportFrom) and v.module)
            for name in names:
                entries = definitions.setdefault(name, [])
                if entries and entries[0][0] != path.name:
                    raise ValueError(f"ambiguous CAD definition: {name}")
                entries.append((path.name, ast.dump(node), reads, params, modules))
    return definitions


@cache
def _helper_params(source):
    """Fields read by a standalone helper, e.g. slicecheck's thin-wall rules."""
    tree = ast.parse(source)
    aliases = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import)
               for a in n.names if a.name == "params"}
    fields = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
              and n.module == "params" for a in n.names}
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in aliases:
            fields.add(n.attr)
    return fields


def cache_key(fn):
    """Return the content key and names reached, including shape builders."""
    definitions = _index()
    if fn.__name__ not in definitions:
        raise ValueError(f"unindexed builder: {fn.__name__}")
    seen, todo = set(), [fn.__name__]
    while todo:
        name = todo.pop()
        if name in seen or name not in definitions:
            continue
        seen.add(name)
        for _, _, reads, _, _ in definitions[name]:
            todo.extend(reads)
    h = hashlib.sha256(Path(__file__).read_bytes())
    h.update(str((build123d.__version__, nanocct.__version__, sys.version_info[:3])).encode())
    params, modules = set(), set()
    for name in sorted(seen):
        for module, code, _, fields, imports in definitions[name]:
            h.update(module.encode())
            h.update(code.encode())
            params.update(fields)
            modules.update(imports)
    for module in sorted(modules):
        path = ROOT / (module.split(".")[0] + ".py")
        if path.exists() and not module.startswith("cad_"):
            h.update(path.read_bytes())
            params.update(_helper_params(path.read_text()))
    for field in sorted(params):
        h.update(f"{field}={getattr(P, field)!r};".encode())
    if "PCB" in seen:
        h.update((ROOT / "pcb_reva.json").read_bytes())
    if "PCB_LOOK_STEP" in seen:
        from cad_pcb import PCB_LOOK_STEP
        h.update(PCB_LOOK_STEP.read_bytes())
    return h.hexdigest()[:24], sorted(seen)


def _archive(path, result):
    """Binary OCC solids plus JSON for labels, colours and test-piece frames."""
    from build123d.persistence import serialize_shape
    from zipfile import ZipFile

    def encode(value):
        if isinstance(value, build123d.Shape):
            name = str(len(out.filelist))
            out.writestr(name, serialize_shape(value.wrapped))
            kind = "solid" if isinstance(value, build123d.Solid) else "part"
            return {"shape": name, "kind": kind, "label": value.label,
                    "colour": list(value.color) if value.color is not None else None}
        if isinstance(value, build123d.Vector):
            return {"vector": list(value)}
        if isinstance(value, build123d.Location):
            tr = value.wrapped.Transformation()
            return {"frame": [tr.Value(i, j) for i in range(1, 4) for j in range(1, 5)]}
        if isinstance(value, tuple):
            return {"tuple": [encode(v) for v in value]}
        if isinstance(value, list):
            return [encode(v) for v in value]
        if isinstance(value, dict):
            return {k: encode(v) for k, v in value.items()}
        return value

    with ZipFile(path, "w") as out:
        out.writestr("parts.json", json.dumps(encode(result)))


def _restore(path):
    from build123d.persistence import deserialize_shape
    from nanocct.gp import gp_Trsf
    from nanocct.TopLoc import TopLoc_Location
    from zipfile import ZipFile

    def decode(item):
        if "shape" in item:
            cls = build123d.Solid if item["kind"] == "solid" else build123d.Part
            part = cls(deserialize_shape(src.read(item["shape"])))
            part.label = item["label"]
            if item["colour"] is not None:
                part.color = build123d.Color(*item["colour"])
            return part
        if "frame" in item:
            tr = gp_Trsf()
            tr.SetValues(*item["frame"])
            return build123d.Location(TopLoc_Location(tr))
        if "tuple" in item:
            return tuple(item["tuple"])
        if "vector" in item:
            return build123d.Vector(*item["vector"])
        return item

    with ZipFile(path) as src:
        return json.loads(src.read("parts.json"), object_hook=decode)


def fresh_shape(fn):
    """One build per input set across processes, private copies for each caller."""
    from inspect import signature
    from zipfile import BadZipFile
    spec = signature(fn)

    @cache
    def build(key, args):
        from cad_common import SHAPES
        SHAPES.mkdir(parents=True, exist_ok=True)
        arg_key = hashlib.sha256(repr(args).encode()).hexdigest()[:16]
        path = SHAPES / f"{fn.__name__}-{key}-{arg_key}.zip"
        try:
            result = _restore(path)
            os.utime(path)
            return result
        except (FileNotFoundError, BadZipFile, ValueError, KeyError):
            pass
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        _archive(tmp, fn(*args))
        result = _restore(tmp)
        tmp.replace(path)
        return result

    @wraps(fn)
    def fresh(*args, **kwargs):
        bound = spec.bind(*args, **kwargs)
        bound.apply_defaults()
        return copy.deepcopy(build(cache_key(fn)[0], bound.args))
    return fresh


def checked(group, reuse):
    """Only targeted builds can read a pass. Never retain a failed pass."""
    from cad_common import SHAPES
    folder = SHAPES.parent / "enclosure-checks"
    key, _ = cache_key(group)
    path = folder / f"{group.__name__}-{key}.json"
    if reuse:
        try:
            record = json.loads(path.read_text())
            if (isinstance(record, dict) and record.get("key") == key
                    and isinstance(record.get("notes"), list)
                    and all(isinstance(n, str) for n in record["notes"])):
                print("   reused", group.__name__)
                return [], record["notes"]
        except (OSError, ValueError):
            pass
    path.unlink(missing_ok=True)
    fails, notes = group()
    if not fails:
        folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"key": key, "notes": notes}))
        tmp.replace(path)
    return fails, notes

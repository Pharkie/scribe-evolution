"""Standard-library source fingerprint for production assembly illustrations."""
import ast
import hashlib
import symtable


# Only these modules mix validation with figure code. Keep full sources for
# all geometry modules even if the current guide doesn't call their builders.
MIXED = {"cad_common", "cad_checks", "cad_groups", "cad_head_checks", "cad_runner", "model"}
CLI_GUARD = ast.dump(ast.parse('if __name__ == "__main__": main()').body[0])
DYNAMIC = {"getattr", "setattr", "delattr", "globals", "locals", "vars", "eval", "exec",
           "__dict__", "__import__", "importlib"}


def plain_function(node, postponed_annotations):
    if not isinstance(node, ast.FunctionDef) or node.decorator_list:
        return False
    # Defaults and decorators can execute during import, even when the function
    # is never called. Leave those definitions in the fingerprint.
    defaults = node.args.defaults + [d for d in node.args.kw_defaults if d is not None]
    try:
        for default in defaults:
            ast.literal_eval(default)
    except (ValueError, TypeError):
        return False
    return postponed_annotations or not (
        node.returns or any(a.annotation for a in ast.walk(node.args) if isinstance(a, ast.arg)))


def source_of(node, source):
    lines = source.decode().splitlines(keepends=True)
    first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
    return "".join(lines[first - 1:node.end_lineno])


def global_reads(table):
    names = {s.get_name() for s in table.get_symbols() if s.is_global() and s.is_referenced()}
    for child in table.get_children():
        names.update(global_reads(child))
    return names


def figure_key(root):
    files = {p.stem: p for p in sorted(root.glob("cad_*.py"))}
    files.update({name: root / (name + ".py") for name in ("guide_figures", "howto", "model", "params")})
    sources = {name: path.read_bytes() for name, path in files.items()}
    trees = {name: ast.parse(source) for name, source in sources.items()}
    candidates = {}
    for module in MIXED & trees.keys():
        tree = trees[module]
        postponed = any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
                        and any(a.name == "annotations" for a in n.names) for n in tree.body)
        for node in tree.body:
            if plain_function(node, postponed) and sum(
                    isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == node.name
                    for n in tree.body) == 1:
                candidates.setdefault(node.name, []).append((module, node))

    module_aliases = {
        module: {a.asname or a.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                 for a in node.names if a.name in MIXED}
        for module, tree in trees.items()
    }
    omitted = {(module, node.name) for entries in candidates.values() for module, node in entries}
    pending = []
    for module, tree in trees.items():
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and (module, node.name) in omitted:
                continue
            if module == "model" and ast.dump(node) == CLI_GUARD:
                continue  # model is imported by the guide, never run as a CLI
            if isinstance(node, ast.ImportFrom):
                # A direct function import binds a name but doesn't execute
                # its body. Keep aliased and wildcard imports conservative.
                for alias in node.names:
                    if alias.asname or (node.module, alias.name) not in omitted:
                        pending.append((module, alias))
                continue
            pending.append((module, node))

    while pending and omitted:
        module, node = pending.pop()
        names = (set() if isinstance(node, ast.alias) else
                 global_reads(symtable.symtable(source_of(node, sources[module]), module, "exec")))
        for n in ast.walk(node):
            if isinstance(n, ast.Attribute):
                names.add(n.attr)  # e.g. guide_figures' m.base()
            elif isinstance(n, ast.alias):
                names.add(n.name)
        # The two known getattr uses in cad_cache read parameter values and
        # syntax metadata. Other reflection or passing a CAD module around
        # could hide a reference from static analysis.
        attributes = {n.value for n in ast.walk(node) if isinstance(n, ast.Attribute)}
        escapes = any(isinstance(n, ast.Name) and n.id in module_aliases[module]
                      and n not in attributes for n in ast.walk(node))
        dynamic = names & DYNAMIC
        if module == "cad_cache" and "getattr" in dynamic:
            known = {ast.dump(ast.parse(expr, mode="eval").body) for expr in
                     ('getattr(node, "decorator_list", [])', 'getattr(P, field)')}
            calls = {n.func for n in ast.walk(node) if isinstance(n, ast.Call) and ast.dump(n) in known}
            if all(n in calls for n in ast.walk(node) if isinstance(n, ast.Name) and n.id == "getattr"):
                dynamic.remove("getattr")
        if "*" in names or dynamic or escapes:
            omitted.clear()
            break
        for name in names:
            for owner, definition in candidates.get(name, ()):
                if (owner, name) in omitted:
                    omitted.remove((owner, name))
                    pending.append((owner, definition))

    h = hashlib.sha256()
    for module, source in sorted(sources.items()):
        if module in MIXED:
            nodes = []
            for node in trees[module].body:
                if isinstance(node, ast.FunctionDef) and (module, node.name) in omitted:
                    continue
                if isinstance(node, ast.ImportFrom):
                    # Stable across Python versions and formatting of multi-line
                    # imports. Preserve binding source and order for every used alias.
                    aliases = [a.name + (" as " + a.asname if a.asname else "")
                               for a in node.names if a.asname or (node.module, a.name) not in omitted]
                    nodes.append(f"from {'.' * node.level}{node.module or ''} import " + ", ".join(aliases))
                else:
                    nodes.append(source_of(node, source))
            source = "\n".join(nodes).encode()
        h.update(module.encode() + b"\0" + hashlib.sha256(source).digest())
    for name in ("guide_fingerprint.py", "pcb_reva.json", "requirements.txt"):
        h.update(name.encode() + b"\0" + hashlib.sha256((root / name).read_bytes()).digest())
    return h.hexdigest()

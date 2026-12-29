"""Check or regenerate reference tables without importing the ML application."""

import argparse
import ast
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/rag_study_assistant"


def parse(name):
    return ast.parse((SRC / name).read_text(encoding="utf8"))


def code(value):
    return "`" + str(value).replace("|", "&#124;") + "`"


def table(headers, rows):
    lines = [headers, ["---"] * len(headers), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def models(files):
    definitions = {}
    for name in files:
        for cls in parse(name).body:
            if not isinstance(cls, ast.ClassDef):
                continue
            fields = {}
            for base in cls.bases:
                fields.update(definitions.get(ast.unparse(base), {}))
            for node in cls.body:
                if not isinstance(node, ast.AnnAssign):
                    continue
                default = node.value
                limits = {}
                if isinstance(default, ast.Call) and ast.unparse(default.func) == "Field":
                    limits = {kw.arg: ast.unparse(kw.value) for kw in default.keywords}
                    default = limits.pop("default", limits.pop("default_factory", None))
                elif default is not None:
                    default = ast.unparse(default)
                fields[node.target.id] = (
                    ast.unparse(node.annotation).replace(" | ", " or "),
                    default if default is not None else "Required",
                    ", ".join(f"{k}={v}" for k, v in limits.items()) or "—",
                )
            if fields:
                definitions[cls.name] = fields
    return definitions


def config():
    settings = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf8"))
    definitions = models(["config.py"])
    groups = definitions["AppConfig"]
    if groups.keys() != settings.keys():
        raise ValueError("Config groups differ from AppConfig")
    rows = []
    for group, items in settings.items():
        fields = definitions[groups[group][0]]
        if fields.keys() != items.keys():
            raise ValueError(f"Check {group} settings against config.py")
        for name, value in items.items():
            annotation, _, limits = fields[name]
            rows.append(
                [code(f"{group}.{name}"), code(json.dumps(value)), code(annotation), limits]
            )
    return table(["Key", "YAML value", "Type", "Validation"], rows)


def routes():
    rows = []
    for name in ("api/auth.py", "api/main.py"):
        module = parse(name)
        constants = {
            n.targets[0].id: n.value
            for n in module.body
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
        }
        for fn in module.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in fn.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(
                    decorator.func, ast.Attribute
                ):
                    continue
                if ast.unparse(decorator.func.value) not in ("app", "router"):
                    continue
                method = decorator.func.attr.upper()
                if method == "MIDDLEWARE":
                    continue
                path = decorator.args[0]
                if isinstance(path, ast.Name):
                    path = constants[path.id]
                rows.append([method, code(ast.literal_eval(path)), code(fn.name)])
    return table(["Method", "Route", "Handler"], rows)


def schemas():
    pages = []
    for name, fields in models(["schemas.py", "api/schemas.py", "api/auth.py"]).items():
        rows = [
            [code(field), code(kind), code(default), code(limits)]
            for field, (kind, default, limits) in fields.items()
        ]
        pages.append(f"## {name}\n\n" + table(["Field", "Type", "Default", "Constraints"], rows))
    return "\n\n".join(pages)


def cli():
    rows = []
    for name in ("invitations", "feedback", "verification_email"):
        for call in ast.walk(parse(name + ".py")):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            if call.func.attr != "add_argument":
                continue
            arg = ast.literal_eval(call.args[0])
            kwargs = {k.arg: ast.literal_eval(k.value) for k in call.keywords}
            choices = ", ".join(kwargs.get("choices", []))
            rule = choices or ("required" if kwargs.get("required") else "optional")
            rows.append([code("rag_study_assistant." + name), code(arg), rule])
    return table(["Module", "Argument", "Choices or requirement"], rows)


def layout():
    rows = []
    for subdir in (SRC, SRC / "api", ROOT / "scripts"):
        files = sorted(p.name for p in subdir.glob("*.py") if not p.name.startswith("_"))
        rows.append([code(subdir.relative_to(ROOT).as_posix()), ", ".join(map(code, files))])
    return table(["Directory", "Python modules"], rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    title, body = (ROOT / "documentation/STYLE.md").read_text(encoding="utf8")[2:].split("\n\n", 1)
    style = ROOT / "documentation/src/content/docs/reference/style.md"
    description = json.dumps(body.splitlines()[0], ensure_ascii=False)
    expected = f"---\ntitle: {json.dumps(title)}\ndescription: {description}\n---\n\n{body}"
    if args.write:
        style.write_text(expected, encoding="utf8", newline="\n")
    elif style.read_text(encoding="utf8") != expected:
        raise SystemExit("Stale style guide. Run python documentation/tools/generate.py --write")
    for page, generator in [
        ("config", config),
        ("api-cli", routes),
        ("schemas", schemas),
        ("layout", layout),
    ]:
        path = ROOT / f"documentation/src/content/docs/reference/{page}.md"
        current = path.read_text(encoding="utf8")
        marker = f"<!-- generated:{generator.__name__} -->"
        start, rest = current.split(marker)
        _, end = rest.split("<!-- end -->", 1)
        updated = f"{start}{marker}\n\n{generator()}\n\n<!-- end -->{end}"
        if page == "api-cli":
            head, tail = updated.split("<!-- generated:cli -->")
            _, tail = tail.split("<!-- end -->", 1)
            updated = f"{head}<!-- generated:cli -->\n\n{cli()}\n\n<!-- end -->{tail}"
        if updated != current:
            if not args.write:
                raise SystemExit(
                    f"Stale {page}. Run python documentation/tools/generate.py --write"
                )
            path.write_text(updated, encoding="utf8", newline="\n")
    print("Reference tables match the code.")


if __name__ == "__main__":
    main()

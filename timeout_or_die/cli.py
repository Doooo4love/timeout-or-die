import argparse
import ast
import json
import os
import re
import sys
from dataclasses import asdict, dataclass

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".tox"}
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "request", "stream"}
# module -> methods that need a timeout= keyword
PY_MODULE_CALLS = {
    "requests": HTTP_METHODS,
    "httpx": HTTP_METHODS,
    "subprocess": {"run", "call", "check_call", "check_output", "Popen"},
    "socket": {"create_connection"},
    "urllib.request": {"urlopen"},
    "urllib2": {"urlopen"},
}
JS_EXT = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}


@dataclass
class Finding:
    path: str
    line: int
    call: str
    detail: str


def _timeout_state(node):
    """'missing', 'none', 'value', or 'kwargs' (can't tell, give benefit of the doubt)."""
    for kw in node.keywords:
        if kw.arg is None:
            return "kwargs"
        if kw.arg == "timeout":
            if isinstance(kw.value, ast.Constant) and kw.value.value is None:
                return "none"
            return "value"
    return "missing"


def scan_python(text, path="<text>"):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = text.splitlines()
    # local name -> (module, original name or None for module itself)
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name in PY_MODULE_CALLS or a.name.split(".")[0] in PY_MODULE_CALLS:
                    aliases[a.asname or a.name.split(".")[0]] = (a.name, None)
        elif isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                aliases[a.asname or a.name] = (node.module, a.name)

    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        label = None
        func = node.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            mod, orig = aliases.get(func.value.id, (None, None))
            if mod and orig is None and func.attr in PY_MODULE_CALLS.get(mod, set()):
                label = "%s.%s" % (mod, func.attr)
            elif mod == "urllib" and func.attr == "urlopen":
                label = "urllib.request.urlopen"
        elif isinstance(func, ast.Name):
            mod, orig = aliases.get(func.id, (None, None))
            if mod and orig in PY_MODULE_CALLS.get(mod, set()):
                label = "%s.%s" % (mod, orig)
        if not label:
            continue
        if 0 < node.lineno <= len(lines) and "timeout-ok" in lines[node.lineno - 1]:
            continue
        state = _timeout_state(node)
        if state == "missing":
            findings.append(Finding(path, node.lineno, label,
                                    "no timeout; this can hang forever"))
        elif state == "none":
            findings.append(Finding(path, node.lineno, label,
                                    "timeout=None means wait forever, on purpose or not"))
    return findings


def _call_text(text, start):
    """Text of a call starting at its opening paren, best-effort brace matching."""
    depth, quote, i = 0, None, start
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'`":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return text[start:start + 2000]


JS_CALLS = [
    (re.compile(r"\bfetch\s*\("), "fetch", ("signal", "AbortSignal")),
    (re.compile(r"\baxios(?:\.(?:get|post|put|patch|delete|head|request))?\s*\("),
     "axios", ("timeout", "signal")),
    (re.compile(r"\bhttps?\.(?:get|request)\s*\("), "http.get/request", ("timeout", "signal")),
]


def scan_js(text, path="<text>"):
    findings = []
    lines = text.splitlines()
    for pattern, label, markers in JS_CALLS:
        for m in pattern.finditer(text):
            lineno = text.count("\n", 0, m.start()) + 1
            if "timeout-ok" in lines[lineno - 1]:
                continue
            call = _call_text(text, m.end() - 1)
            if not any(marker in call for marker in markers):
                hint = "pass an AbortSignal" if label == "fetch" else "set a timeout"
                findings.append(Finding(path, lineno, label,
                                        "no timeout in this call; %s" % hint))
    return sorted(findings, key=lambda f: f.line)


def iter_files(paths):
    for p in paths:
        if os.path.isfile(p):
            yield p
        elif os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for name in sorted(files):
                    if name.endswith(".py") or os.path.splitext(name)[1] in JS_EXT:
                        yield os.path.join(root, name)


def scan_paths(paths):
    findings, scanned = [], 0
    for path in iter_files(paths):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        scanned += 1
        findings.extend(scan_python(text, path) if path.endswith(".py")
                        else scan_js(text, path))
    return findings, scanned


def main(argv=None):
    ap = argparse.ArgumentParser(prog="timeout-or-die",
                                 description="Flag calls that can hang forever for lack of a timeout.")
    ap.add_argument("paths", nargs="*", default=["."], help="files or directories (default: .)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args(argv)

    findings, scanned = scan_paths(args.paths)
    if args.format == "json":
        print(json.dumps({"files_scanned": scanned,
                          "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        for f in findings:
            print("%s:%d  %s - %s" % (f.path, f.line, f.call, f.detail))
        print("\n%d call(s) that can hang forever, in %d file(s) scanned"
              % (len(findings), scanned))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())

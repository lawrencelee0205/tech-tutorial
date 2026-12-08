"""Shared helpers for the cloud track's check scripts. Python 3 stdlib only.

YAML: uses PyYAML when it's installed, otherwise a small built-in parser that
covers the subset these lessons use (block maps and lists, quoted and plain
scalars, flow lists/maps, `|` and `>` block scalars, `---` documents).
Set INFRA_MINIYAML=1 to force the built-in parser.
"""

import os
import re
import sys


class CheckFailed(Exception):
    pass


def fail(msg):
    raise CheckFailed(msg)


def require(cond, msg):
    if not cond:
        fail(msg)


def run(main):
    """Run a check's main(); print FAIL: <reason> and exit 1 on failure."""
    try:
        main()
    except CheckFailed as e:
        print(f"FAIL: {e}")
        sys.exit(1)


def get(obj, path, default=None):
    """get(d, "spec.template.spec.containers.0.image")"""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            if part in cur:
                cur = cur[part]
            elif part == "on" and True in cur:  # PyYAML (YAML 1.1) reads `on:` as True
                cur = cur[True]
            else:
                return default
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return default
    return cur


def read(path):
    require(os.path.isfile(path), f"missing file {path}")
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_yaml_all(path):
    text = read(path)
    try:
        if os.environ.get("INFRA_MINIYAML"):
            raise ImportError
        import yaml  # type: ignore

        try:
            docs = list(yaml.safe_load_all(text))
        except yaml.YAMLError as e:
            fail(f"{os.path.basename(path)} is not valid YAML: {e}")
    except ImportError:
        try:
            docs = MiniYAML.load_all(text)
        except ValueError as e:
            fail(f"{os.path.basename(path)}: {e}")
    return [d for d in docs if d is not None]


def load_yaml(path):
    docs = load_yaml_all(path)
    require(docs, f"{os.path.basename(path)} is empty (still all TODOs?)")
    return docs[0]


def find_kind(docs, kind):
    return [d for d in docs if isinstance(d, dict) and d.get("kind") == kind]


def image_is_pinned(image):
    """True if the image has an explicit tag (not latest) or a digest."""
    if not isinstance(image, str) or not image:
        return False
    if "@sha256:" in image:
        return True
    last = image.rsplit("/", 1)[-1]
    if ":" not in last:
        return False
    return last.split(":", 1)[1] not in ("", "latest")


def load_json(path):
    import json

    text = read(path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        fail(f"{os.path.basename(path)} is not valid JSON: {e}")


# --------------------------------------------------------------------------
# Terraform (HCL) helpers: good enough for structural checks, not a parser
# --------------------------------------------------------------------------


def strip_hcl_comments(text):
    """Remove /* */, # and // comments (outside double-quoted strings)."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(re.sub(r'^((?:[^"#/]|"[^"]*"|/(?!/))*?)\s*(#|//).*$', r"\1", line) for line in text.splitlines())


def load_tf(directory):
    """All *.tf files in a directory, concatenated, comments stripped."""
    import glob

    files = sorted(glob.glob(os.path.join(directory, "*.tf")))
    require(files, f"no .tf files found in {directory}")
    return strip_hcl_comments("\n".join(read(f) for f in files))


def hcl_blocks(text, kind):
    """{"label1.label2": body} for every `kind "a" "b" {` block (any nesting level)."""
    out = {}
    for m in re.finditer(rf'(?m)^\s*{kind}((?:\s+"[^"]*")*)\s*\{{', text):
        depth, i = 1, m.end()
        while depth and i < len(text):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        labels = ".".join(re.findall(r'"([^"]*)"', m.group(1)))
        key, n = labels, 2
        while key in out:  # repeated unlabeled blocks (rule {}, ingress {}): rule, rule#2, ...
            key, n = f"{labels}#{n}", n + 1
        out[key] = text[m.end():i - 1]
    return out


def hcl_attr(body, name):
    """Raw value text of `name = value` (first match, single line), or None."""
    m = re.search(rf"(?m)^\s*{name}\s*=\s*(.+?)\s*$", body)
    return m.group(1) if m else None


def hcl_true(body, name):
    return hcl_attr(body, name) == "true"


def resources_of(tf, rtype):
    """{name: body} for every resource of a type."""
    res = hcl_blocks(tf, "resource")
    return {k.split(".", 1)[1]: v for k, v in res.items() if k.split(".", 1)[0] == rtype}


# --------------------------------------------------------------------------
# Minimal YAML subset parser (fallback when PyYAML is not installed)
# --------------------------------------------------------------------------

_KEY_RE = re.compile(r"""^("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s'"\[\]{}#&*!|>%@`-][^#]*?|-[^\s][^#]*?)\s*:(?:\s+|$)""")


def _strip_comment(s):
    q = None
    for i, c in enumerate(s):
        if q:
            if c == q:
                q = None
        elif c in "'\"" and (i == 0 or s[i - 1] in " \t[{,:"):
            q = c
        elif c == "#" and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s.rstrip()


def _split_flow(s):
    parts, depth, q, cur = [], 0, None, ""
    for c in s:
        if q:
            cur += c
            if c == q:
                q = None
            continue
        if c in "'\"":
            q = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        if c == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += c
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _scalar(s):
    s = s.strip()
    if s == "":
        return None
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        return s[1:-1].replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
    if s.startswith("'") and s.endswith("'") and len(s) >= 2:
        return s[1:-1].replace("''", "'")
    if s.startswith("[") and s.endswith("]"):
        return [_scalar(p) for p in _split_flow(s[1:-1])]
    if s.startswith("{") and s.endswith("}"):
        out = {}
        for p in _split_flow(s[1:-1]):
            k, _, v = p.partition(":")
            out[_scalar(k)] = _scalar(v)
        return out
    low = s.lower()
    if low in ("true",):
        return True
    if low in ("false",):
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"[-+]?\d+", s):
        return int(s)
    if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?", s):
        return float(s)
    return s


class MiniYAML:
    def __init__(self, text):
        self.lines = text.replace("\t", "  ").splitlines()
        self.i = 0

    @classmethod
    def load_all(cls, text):
        docs, cur = [], []
        for line in text.splitlines():
            if re.match(r"^---\s*(#.*)?$", line):
                docs.append("\n".join(cur))
                cur = []
            elif re.match(r"^\.\.\.\s*$", line):
                continue
            else:
                cur.append(line)
        docs.append("\n".join(cur))
        return [cls(d).parse() for d in docs]

    def _peek(self):
        while self.i < len(self.lines):
            raw = self.lines[self.i]
            content = _strip_comment(raw.lstrip(" "))
            if content:
                return len(raw) - len(raw.lstrip(" ")), content
            self.i += 1
        return None

    def _err(self, msg):
        raise ValueError(f"line {self.i + 1}: {msg}")

    def parse(self):
        sig = self._peek()
        if sig is None:
            return None
        val = self._block(sig[0])
        if self._peek() is not None:
            self._err("unexpected content (check indentation)")
        return val

    def _block(self, ind):
        sig = self._peek()
        if sig[1] == "-" or sig[1].startswith("- "):
            return self._seq(ind)
        if _KEY_RE.match(sig[1]):
            return self._map(ind)
        self.i += 1
        return _scalar(sig[1])

    def _map(self, ind):
        d = {}
        while True:
            sig = self._peek()
            if sig is None or sig[0] < ind:
                break
            if sig[0] > ind:
                self._err("bad indentation")
            content = sig[1]
            if content == "-" or content.startswith("- "):
                break
            m = _KEY_RE.match(content)
            if not m:
                self._err(f"expected 'key: value', got {content!r}")
            key = _scalar(m.group(1))
            rest = content[m.end():]
            self.i += 1
            d[key] = self._value(rest, ind, in_map=True)
        return d

    def _value(self, rest, ind, in_map=False):
        rest = rest.strip()
        if rest.startswith("|") or rest.startswith(">"):
            return self._block_scalar(ind, rest)
        if rest:
            return _scalar(rest)
        sig = self._peek()
        if sig is None:
            return None
        if sig[0] > ind:
            return self._block(sig[0])
        if in_map and sig[0] == ind and (sig[1] == "-" or sig[1].startswith("- ")):
            return self._seq(ind)
        return None

    def _seq(self, ind):
        out = []
        while True:
            sig = self._peek()
            if sig is None or sig[0] < ind:
                break
            if sig[0] > ind:
                self._err("bad indentation in list")
            content = sig[1]
            if not (content == "-" or content.startswith("- ")):
                break
            item = content[1:]
            pad = len(item) - len(item.lstrip(" "))
            item = item.strip()
            if item == "":
                self.i += 1
                out.append(self._value("", ind))
            elif item.startswith("- ") or _KEY_RE.match(item) and not item[0] in "[{":
                # Re-read the rest of this line as a nested block at its column.
                self.lines[self.i] = " " * (ind + 1 + pad) + item
                out.append(self._block(ind + 1 + pad))
            else:
                self.i += 1
                out.append(self._value(item, ind))
        return out

    def _block_scalar(self, ind, header):
        style, chomp = header[0], header[1:].strip()
        body, block_ind = [], None
        while self.i < len(self.lines):
            raw = self.lines[self.i]
            if raw.strip() == "":
                body.append("")
                self.i += 1
                continue
            cur = len(raw) - len(raw.lstrip(" "))
            if cur <= ind:
                break
            if block_ind is None:
                block_ind = cur
            body.append(raw[block_ind:])
            self.i += 1
        while body and body[-1] == "":
            body.pop()
        text = "\n".join(body) if style == "|" else " ".join(x for x in body if x)
        return text if chomp.startswith("-") else text + "\n"


if __name__ == "__main__":  # debug: python3 checklib.py file.yaml
    import json

    for doc in load_yaml_all(sys.argv[1]):
        print(json.dumps(doc, indent=2, default=str))

"""Scenario files: what to run, how to recover, and the rules that must hold afterwards.

The format is a small subset of YAML, parsed here so the tool needs nothing beyond the
standard library: scalars, one level of nested mappings, and lists of scalars or mappings.
"""
import os
import re
from dataclasses import dataclass, field

_KEY = re.compile(r"^([A-Za-z_][\w.-]*):(?:\s+(.*))?$")


class ScenarioError(Exception):
    pass


def _strip_comment(line):
    out, quote = [], None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1]
    return text


def _rows(text):
    rows = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw.replace("\t", "    "))
        if line.strip():
            rows.append((len(line) - len(line.lstrip()), line.strip(), number))
    return rows


def _parse_block(rows, i, indent):
    """Parse the block starting at rows[i], whose lines sit at exactly `indent`."""
    if rows[i][1].startswith("- "):
        items = []
        while i < len(rows) and rows[i][0] == indent and rows[i][1].startswith("- "):
            ind, text, number = rows[i]
            body = text[2:].strip()
            inner = ind + 2
            if _KEY.match(body):
                # "- key: value" opens a mapping whose other keys are indented under it.
                sub = [(inner, body, number)]
                i += 1
                while i < len(rows) and rows[i][0] >= inner:
                    sub.append(rows[i])
                    i += 1
                value, _ = _parse_block(sub, 0, inner)
                items.append(value)
            else:
                items.append(_scalar(body))
                i += 1
        return items, i

    mapping = {}
    while i < len(rows) and rows[i][0] == indent:
        ind, text, number = rows[i]
        m = _KEY.match(text)
        if not m:
            raise ScenarioError("line %d: expected 'key: value', got %r" % (number, text))
        key, rest = m.group(1), m.group(2)
        i += 1
        if rest is not None and rest.strip():
            mapping[key] = _scalar(rest)
        elif i < len(rows) and rows[i][0] > indent:
            mapping[key], i = _parse_block(rows, i, rows[i][0])
        else:
            mapping[key] = ""
    if i < len(rows) and rows[i][0] > indent:
        raise ScenarioError("line %d: unexpected indentation" % rows[i][2])
    return mapping, i


def parse_text(text):
    rows = _rows(text)
    if not rows:
        return {}
    value, i = _parse_block(rows, 0, rows[0][0])
    if i != len(rows):
        raise ScenarioError("line %d: could not parse %r" % (rows[i][2], rows[i][1]))
    return value


def _size_mib(text):
    m = re.fullmatch(r"(\d+)\s*([MG])i?B?", str(text).strip(), re.I)
    if not m:
        raise ScenarioError("disk_size must look like 64M or 1G, got %r" % text)
    return int(m.group(1)) * (1024 if m.group(2).upper() == "G" else 1)


@dataclass
class Rule:
    name: str
    check: str
    after_ack: str = None


@dataclass
class Scenario:
    name: str
    workload: str
    rules: list
    path: str = ""      # absolute
    source: str = ""    # as the user named it
    disk_mib: int = 64
    mount: str = "/blackout"
    setup: str = ""
    recover: str = ""
    acks: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)  # name on the guest -> path on the host

    def to_json(self):
        return {
            "name": self.name, "source": self.source, "disk_mib": self.disk_mib, "mount": self.mount,
            "setup": self.setup, "workload": self.workload, "recover": self.recover,
            "acks": dict(self.acks),
            "rules": [{"name": r.name, "check": r.check, "after_ack": r.after_ack} for r in self.rules],
        }


def load(path):
    with open(path, encoding="utf-8") as f:
        doc = parse_text(f.read())
    if not isinstance(doc, dict):
        raise ScenarioError("%s: the top level must be a mapping" % path)
    known = {"name", "disk_size", "mount", "setup", "workload", "recover", "acks", "rules", "files"}
    for key in doc:
        if key not in known:
            raise ScenarioError("%s: unknown key %r" % (path, key))
    for key in ("name", "workload", "rules"):
        if not doc.get(key):
            raise ScenarioError("%s: missing %r" % (path, key))

    acks = doc.get("acks") or {}
    rules = []
    for item in doc["rules"]:
        if not isinstance(item, dict) or not item.get("name") or not item.get("check"):
            raise ScenarioError("%s: every rule needs a name and a check command" % path)
        after = item.get("after_ack") or None
        if after and after not in acks:
            raise ScenarioError("%s: rule %r refers to unknown ack %r" % (path, item["name"], after))
        rules.append(Rule(item["name"], item["check"], after))
    for name, pattern in acks.items():
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ScenarioError("%s: ack %r is not a valid pattern: %s" % (path, name, exc))

    base = os.path.dirname(os.path.abspath(path))
    files = {}
    for guest_name, host_path in (doc.get("files") or {}).items():
        full = os.path.normpath(os.path.join(base, host_path))
        if not os.path.isfile(full):
            raise ScenarioError("%s: file %r not found at %s (run 'make' first?)" % (path, guest_name, full))
        files[guest_name] = full

    mount = doc.get("mount") or "/blackout"
    if not re.fullmatch(r"/[\w./-]+", mount):
        raise ScenarioError("%s: mount must be an absolute path, got %r" % (path, mount))
    return Scenario(
        name=doc["name"], workload=doc["workload"], rules=rules, path=os.path.abspath(path),
        source=path,
        disk_mib=_size_mib(doc.get("disk_size", "64M")), mount=mount,
        setup=doc.get("setup", ""), recover=doc.get("recover", ""), acks=acks, files=files)

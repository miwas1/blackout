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
        if key in mapping:
            raise ScenarioError("line %d: duplicate key %r" % (number, key))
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
    mib = int(m.group(1)) * (1024 if m.group(2).upper() == "G" else 1)
    if mib < 8:
        raise ScenarioError("disk_size must be at least 8M, got %r" % text)
    return mib


@dataclass
class Rule:
    name: str
    check: str
    after_ack: str = None
    operation_id: str = None
    template: str = None

    @classmethod
    def from_json(cls, doc):
        return cls(doc["name"], doc["check"], doc.get("after_ack"), doc.get("operation_id"),
                   doc.get("template"))

    def to_json(self):
        doc = {"name": self.name, "check": self.check, "after_ack": self.after_ack}
        if self.template is not None:
            doc.update(operation_id=self.operation_id, template=self.template)
        return doc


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
    retry: str = ""
    retry_rules: list = field(default_factory=list)
    retry_statuses: list = field(default_factory=lambda: [0])
    timeout: int = 60   # seconds the recovery command and each check may take on the guest
    acks: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)  # name on the guest -> path on the host

    def to_json(self):
        doc = {
            "name": self.name, "source": self.source, "disk_mib": self.disk_mib, "mount": self.mount,
            "setup": self.setup, "workload": self.workload, "recover": self.recover,
            "timeout": self.timeout,
            "acks": dict(self.acks),
            "rules": [r.to_json() for r in self.rules],
        }
        if self.retry:
            doc["retry"] = self.retry
            doc["retry_statuses"] = self.retry_statuses
            doc["retry_rules"] = [{"name": r.name, "check": r.check, "after_ack": None}
                                  for r in self.retry_rules]
        return doc


def _parse_rules(path, raw_rules, acks, allow_after_ack=True, section="rules"):
    if not isinstance(raw_rules, list):
        raise ScenarioError("%s: %r must be a list of rules" % (path, section))
    rules = []
    seen_names = set()
    allowed_keys = {"name", "check", "after_ack"} if allow_after_ack else {"name", "check"}
    for item in raw_rules:
        if not isinstance(item, dict):
            raise ScenarioError("%s: every entry in %r must be a mapping" % (path, section))
        for k in item:
            if k not in allowed_keys:
                raise ScenarioError("%s: unknown key %r in %r" % (path, k, section))
        name, check = item.get("name"), item.get("check")
        if not isinstance(name, str) or not name or not isinstance(check, str) or not check:
            raise ScenarioError("%s: every rule in %r needs a string name and check command" % (path, section))
        if name in seen_names:
            raise ScenarioError("%s: duplicate rule name %r in %r" % (path, name, section))
        seen_names.add(name)
        after = item.get("after_ack") or None
        if after is not None and not isinstance(after, str):
            raise ScenarioError("%s: rule %r after_ack must be a string" % (path, name))
        if after and after not in acks:
            raise ScenarioError("%s: rule %r refers to unknown ack %r" % (path, name, after))
        rules.append(Rule(name, check, after))
    return rules


def load(path):
    with open(path, encoding="utf-8") as f:
        doc = parse_text(f.read())
    if not isinstance(doc, dict):
        raise ScenarioError("%s: the top level must be a mapping" % path)
    known = {"name", "disk_size", "mount", "setup", "workload", "recover", "retry", "retry_rules", "retry_statuses",
             "timeout", "acks", "rules", "files"}
    for key in doc:
        if key not in known:
            raise ScenarioError("%s: unknown key %r" % (path, key))
    for key in ("name", "workload", "rules"):
        if not doc.get(key):
            raise ScenarioError("%s: missing %r" % (path, key))
    for key in ("name", "disk_size", "mount", "setup", "workload", "recover", "retry"):
        if key in doc and not isinstance(doc[key], str):
            raise ScenarioError("%s: %r must be a string" % (path, key))

    raw_acks = doc.get("acks")
    if raw_acks is None or raw_acks == "":
        acks = {}
    elif not isinstance(raw_acks, dict):
        raise ScenarioError("%s: 'acks' must be a mapping of name to pattern" % path)
    else:
        acks = {}
        for name, pattern in raw_acks.items():
            if not isinstance(pattern, str) or not pattern:
                raise ScenarioError("%s: ack %r pattern must be a non-empty string" % (path, name))
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ScenarioError("%s: ack %r is not a valid pattern: %s" % (path, name, exc))
            acks[name] = pattern

    rules = _parse_rules(path, doc["rules"], acks, allow_after_ack=True, section="rules")
    retry = doc.get("retry", "")
    raw_statuses = doc.get("retry_statuses", ["0"])
    if "retry_statuses" in doc and not retry:
        raise ScenarioError("%s: 'retry_statuses' requires a 'retry' command" % path)
    if not isinstance(raw_statuses, list) or not raw_statuses or any(
        not isinstance(code, str) or not re.fullmatch(r"[0-9]{1,3}", code)
        or int(code) > 125 for code in raw_statuses
    ):
        raise ScenarioError("%s: 'retry_statuses' must list exit codes from 0 through 125" % path)
    retry_statuses = sorted({int(code) for code in raw_statuses})
    raw_retry_rules = doc.get("retry_rules")
    if raw_retry_rules and not retry:
        raise ScenarioError("%s: 'retry_rules' requires a 'retry' command" % path)
    if retry:
        if raw_retry_rules:
            retry_rules = _parse_rules(path, raw_retry_rules, acks, allow_after_ack=False,
                                       section="retry_rules")
        else:
            if any(r.after_ack and "id" in re.compile(acks[r.after_ack]).groupindex for r in rules):
                raise ScenarioError("%s: retry with operation IDs requires explicit 'retry_rules'" % path)
            retry_rules = [Rule(r.name, r.check, None) for r in rules]
    else:
        retry_rules = []

    raw_files = doc.get("files")
    if raw_files is None or raw_files == "":
        raw_files = {}
    elif not isinstance(raw_files, dict):
        raise ScenarioError("%s: 'files' must be a mapping of guest name to host path" % path)

    base = os.path.dirname(os.path.abspath(path))
    files = {}
    for guest_name, host_path in raw_files.items():
        if not isinstance(host_path, str) or not host_path:
            raise ScenarioError("%s: file %r path must be a non-empty string" % (path, guest_name))
        if not re.fullmatch(r"[A-Za-z0-9._-]+", guest_name) or guest_name in (".", ".."):
            raise ScenarioError("%s: invalid guest filename %r" % (path, guest_name))
        full = os.path.normpath(os.path.join(base, host_path))
        if not os.path.isfile(full):
            raise ScenarioError("%s: file %r not found at %s (run 'make' first?)" % (path, guest_name, full))
        files[guest_name] = full

    raw_timeout = doc.get("timeout", "60")
    if not isinstance(raw_timeout, str) or not re.fullmatch(r"[0-9]{1,4}", raw_timeout) \
            or not 1 <= int(raw_timeout) <= 3600:
        raise ScenarioError("%s: 'timeout' must be a number of seconds from 1 to 3600" % path)

    mount = doc.get("mount") or "/blackout"
    parts = [p for p in mount.split("/") if p]
    if not re.fullmatch(r"/[A-Za-z0-9._/-]+", mount) or not parts or any(p in (".", "..") for p in parts):
        raise ScenarioError("%s: mount must be a clean absolute path (not '/'), got %r" % (path, mount))
    mount = "/" + "/".join(parts)

    return Scenario(
        name=doc["name"], workload=doc["workload"], rules=rules, path=os.path.abspath(path),
        source=path,
        disk_mib=_size_mib(doc.get("disk_size", "64M")), mount=mount,
        setup=doc.get("setup", ""), recover=doc.get("recover", ""),
        retry=retry, retry_rules=retry_rules, retry_statuses=retry_statuses,
        timeout=int(raw_timeout), acks=acks, files=files)

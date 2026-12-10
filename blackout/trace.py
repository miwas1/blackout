"""The recorded run: the interposer's trace lines interleaved with the program's output.

Blackout points the program's stdout and stderr, and the interposer's trace, at one file
opened for append. The order of bytes in that file is the order things happened, so an
output line that matches an ack pattern can be placed between two calls.
"""
import re
from bisect import bisect_left
from itertools import accumulate
from dataclasses import dataclass

PREFIX = b"\x01BO\t"


@dataclass
class Call:
    k: int            # 1-based number among the run's file-changing calls
    pid: int
    seq: int          # the interposer's per-process counter, also in the marker block
    name: str
    ret: int
    errno: int
    flags: str
    detail: str

    @property
    def own_sync(self):
        return "S" in self.flags

    @property
    def held(self):
        return "H" in self.flags


@dataclass
class Event:
    after_call: int   # how many calls had completed when it happened
    pid: int
    name: str         # "hold" or "release"
    detail: str
    flags: str = ""


@dataclass
class Output:
    after_call: int
    text: str


@dataclass
class Trace:
    calls: list
    events: list
    outputs: list

    def program_output(self):
        return "".join(o.text for o in self.outputs)

    def find_acks(self, patterns):
        """{ack name: number of calls completed when its text was written}, first match each."""
        found = {}
        for name, pattern in patterns.items():
            rx = re.compile(pattern)
            for out in self.outputs:
                if rx.search(out.text):
                    found[name] = out.after_call
                    break
        return found

    def acknowledgments(self, patterns):
        """Capture the first occurrence of each named ack or each distinct operation ID."""
        events = []
        output = self.program_output()
        ends = list(accumulate(len(out.text) for out in self.outputs))
        for name, pattern in patterns.items():
            rx = re.compile(pattern)
            if "id" not in rx.groupindex:
                first = self.find_acks({name: pattern})
                if name in first:
                    events.append({"name": name, "after_call": first[name]})
                continue
            seen = set()
            for match in rx.finditer(output):
                operation = match.group("id")
                if not operation or operation in seen:
                    continue
                seen.add(operation)
                delivered = max(match.end(), match.end("id"))
                out = self.outputs[bisect_left(ends, delivered)]
                events.append({"name": name, "id": operation, "after_call": out.after_call})
        return sorted(events, key=lambda event: event["after_call"])


def parse(data):
    calls, events, outputs = [], [], []
    pos = 0
    while pos < len(data):
        start = data.find(PREFIX, pos)
        chunk = data[pos:start if start >= 0 else len(data)]
        if chunk:
            outputs.append(Output(len(calls), chunk.decode("utf-8", "replace")))
        if start < 0:
            break
        end = data.find(b"\n", start)
        if end < 0:
            end = len(data)
        fields = data[start + 1:end].decode("utf-8", "replace").split("\t", 8)
        pos = end + 1
        if len(fields) < 9 or end == len(data):
            raise ValueError("incomplete Blackout trace record")
        _, pid, seq, kind, name, ret, err, flags, detail = fields
        if kind == "C":
            calls.append(Call(len(calls) + 1, int(pid), int(seq), name, int(ret), int(err),
                              "" if flags == "-" else flags, detail))
        else:
            events.append(Event(len(calls), int(pid), name, detail, flags))
    return Trace(calls, events, outputs)

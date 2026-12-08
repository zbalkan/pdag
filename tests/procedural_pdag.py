"""PIR01–04: bounded procedural parse-DAG replication, no regex imports.

ASCII inputs and string extraction initially; not the production Grok API.
Primitive contracts follow liblognorm 8b92d01. Named components commit to
one child-first prefix result; they are not arbitrary regex subroutines.
"""
from dataclasses import dataclass
from graphlib import TopologicalSorter
from types import MappingProxyType

from normalization_graph import materialize
from search_budget import NormalizationResourceError

PRIORITY = {"literal": 4, "whitespace": 4, "ipv4": 4, "number": 16,
            "component": 16, "word": 32, "char-to": 32, "rest": 255,
            "char-sep": 32, "string-to": 32, "alpha": 32,
            "quoted-string": 64, "date-iso": 8, "time-24hr": 8, "mac48": 16}
DIGITS = b"0123456789"
ALPHA = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
HEX = DIGITS + b"abcdefABCDEF"
SPACE = b" \t\r\n\v\f"


@dataclass(frozen=True, order=True, slots=True)
class Motif:
    kind: str
    arg: bytes = b""
    field: tuple[str, ...] = ()

    def __post_init__(self):
        if self.kind not in PRIORITY or not isinstance(self.arg, bytes):
            raise ValueError("Invalid parser descriptor")
        if bool(self.arg) != (self.kind in ("literal", "char-to", "char-sep", "string-to", "component")):
            raise ValueError("Invalid parser parameter")
        if self.kind == "string-to" and len(self.arg) < 2:
            raise ValueError("String-to delimiter must have at least two bytes in this pilot")
        if any(not isinstance(p, str) or not p for p in self.field):
            raise ValueError("Invalid field path")
        if not self.arg.isascii() or b"\0" in self.arg:
            raise ValueError("ASCII pilot parameter required")

    def order_key(self):
        return PRIORITY[self.kind], self.kind, self.arg, self.field


def lit(s):
    return Motif("literal", s.encode("ascii"))


def field(kind, name, arg=b""):
    return Motif(kind, arg, (name,))


@dataclass(slots=True)
class Work:
    max_calls: int = 100_000
    max_checks: int = 1_000_000
    calls: int = 0
    checks: int = 0
    candidates: int = 0
    components: int = 0
    backtracks: int = 0
    peak_frames: int = 0

    def call(self):
        if self.calls >= self.max_calls:
            raise NormalizationResourceError("Procedural call limit")
        self.calls += 1

    def check(self):
        if self.checks >= self.max_checks:
            raise NormalizationResourceError("Procedural character-check limit")
        self.checks += 1


def endpoint(m, text, offset, work):
    """Single endpoint, or None. No candidate enumeration in Phase I."""
    if not 0 <= offset <= len(text):
        raise ValueError("Invalid offset")
    n = len(text)
    i = offset
    if m.kind == "literal":
        for byte in m.arg:
            if i == n:
                return None
            work.check()
            if text[i] != byte:
                return None
            i += 1
        return i
    if m.kind == "rest":
        return n
    # These Sagan-driven primitives follow the classical v2.0.9 source
    # (parser.c). In particular quoted-string retains its quotes,
    # char-sep accepts empty values, and date-iso is not a calendar validator.
    if m.kind == "string-to":
        # v2.0.9 starts the delimiter search one byte after the offset.
        for pos in range(offset+1, n-len(m.arg)+1):
            for j, byte in enumerate(m.arg):
                work.check()
                if text[pos+j] != byte:
                    break
            else:
                return pos
        return None
    if m.kind == "quoted-string":
        if i >= n:
            return None
        work.check()
        if text[i] != 34:
            return None
        for pos in range(i+1, n):
            work.check()
            if text[pos] == 34:
                return pos+1
        return None
    if m.kind in ("date-iso", "time-24hr", "mac48"):
        width = {"date-iso": 10, "time-24hr": 8, "mac48": 17}[m.kind]
        if n-i < width:
            return None
        for _ in range(width):
            work.check()
        value = text[i:i+width]
        if m.kind == "date-iso":
            valid = (value[:4].isdigit() and value[4:5] == b"-"
                     and value[5:7].isdigit() and b"01" <= value[5:7] <= b"12"
                     and value[7:8] == b"-" and value[8:].isdigit()
                     and b"01" <= value[8:] <= b"31")
        elif m.kind == "time-24hr":
            valid = (value[:2].isdigit() and b"00" <= value[:2] <= b"23"
                     and value[2:3] == b":" and value[3:5].isdigit()
                     and value[3:5] <= b"59" and value[5:6] == b":"
                     and value[6:].isdigit() and value[6:] <= b"59")
        else:
            separator = value[2]
            valid = (separator in b":-" and
                     all(byte == separator if index % 3 == 2 else byte in HEX
                         for index, byte in enumerate(value)))
        return i+width if valid else None
    if m.kind == "ipv4":
        for octet in range(4):
            start = i
            value = 0
            while i < n and i - start < 3:
                work.check()
                if text[i] not in DIGITS:
                    break
                value = value * 10 + text[i] - 48
                i += 1
            if i == start or value > 255:
                return None
            if octet < 3:
                if i == n:
                    return None
                work.check()
                if text[i] != 46:
                    return None
                i += 1
        return i
    while i < n:
        work.check()
        byte = text[i]
        if m.kind == "number":
            keep = byte in DIGITS
        elif m.kind == "word":
            keep = byte != 32
        elif m.kind == "whitespace":
            keep = byte in SPACE
        elif m.kind == "alpha":
            keep = byte in ALPHA
        elif m.kind in ("char-to", "char-sep"):
            keep = byte not in m.arg
        else:
            raise ValueError("Not a primitive parser")
        if not keep:
            break
        i += 1
    if m.kind == "char-sep":
        return i
    if i == offset or (m.kind == "char-to" and i == n):
        return None
    return i


@dataclass(frozen=True, slots=True)
class Node:
    accepting: tuple[str, ...]
    edges: tuple[tuple[Motif, int], ...]


def compile_trie(rules, *, compact=True):
    """Character-wise literal insertion followed by safe chain compression."""
    edges = [{}]
    terminals = [set()]
    for name, motifs in sorted(rules.items()):
        node = 0
        for motif in motifs:
            parts = (tuple(Motif("literal", bytes((b,))) for b in motif.arg)
                     if motif.kind == "literal" and not motif.field else (motif,))
            for part in parts:
                if part not in edges[node]:
                    edges[node][part] = len(edges)
                    edges.append({})
                    terminals.append(set())
                node = edges[node][part]
        terminals[node].add(name)
    # Trie nodes have exactly one incoming edge. Never merge across a
    # terminal, branch, extracted literal, or component boundary.
    reachable = [0]
    frozen = []
    remap = {0: 0}
    for node in reachable:
        outgoing = []
        # Preserve the pre-compression edge order, not a new order derived
        # from the compacted literal's spelling.
        for motif, child in sorted(edges[node].items(), key=lambda p: p[0].order_key()):
            if compact and motif.kind == "literal" and not motif.field:
                raw = bytearray(motif.arg)
                while not terminals[child] and len(edges[child]) == 1:
                    (following, target), = edges[child].items()
                    if following.kind != "literal" or following.field:
                        break
                    raw.extend(following.arg)
                    child = target
                motif = Motif("literal", bytes(raw))
            remap[child] = len(reachable)
            reachable.append(child)
            outgoing.append((motif, remap[child]))
        frozen.append(Node(tuple(sorted(terminals[node])), tuple(outgoing)))
    return tuple(frozen)


class ProceduralPDAG:
    def __init__(self, rules, components=None, *, compact=True):
        if not rules:
            raise ValueError("No entrypoints")
        components = {name: dict(paths) for name, paths in (components or {}).items()}
        dependencies = {}
        for name, paths in components.items():
            if not paths:
                raise ValueError("Empty component")
            dependencies[name] = {m.arg.decode("ascii") for path in paths.values()
                                  for m in path if m.kind == "component"}
        root_deps = {m.arg.decode("ascii") for path in rules.values()
                     for m in path if m.kind == "component"}
        if (root_deps | set().union(*dependencies.values())) - components.keys():
            raise ValueError("Unknown component")
        depths = {}
        for name in TopologicalSorter(dependencies).static_order():
            depths[name] = 1 + max((depths[d] for d in dependencies[name]), default=0)
            if depths[name] > 16:
                raise ValueError("Component nesting limit")
        self.root = compile_trie(rules, compact=compact)
        self.components = MappingProxyType({n: compile_trie(paths, compact=compact)
                                            for n, paths in components.items()})

    @property
    def nodes(self):
        return len(self.root) + sum(map(len, self.components.values()))

    def run(self, text, work=None):
        if not isinstance(text, bytes) or not text.isascii() or b"\0" in text:
            raise ValueError("ASCII bytes pilot subject required")
        work = Work() if work is None else work

        def walk(nodes, start, partial, inherited=0):
            # Explicit outer DFS stack. Component recursion is acyclic and
            # depth-bounded at construction; a component returns one result.
            stack = [(0, start, (), iter(nodes[0].edges))]
            while stack:
                work.peak_frames = max(work.peak_frames, inherited + len(stack))
                node, offset, assignments, remaining = stack[-1]
                step = next(remaining, None)
                if step is None:
                    if nodes[node].accepting and (partial or offset == len(text)):
                        record = materialize(assignments)
                        if record is not None:
                            return nodes[node].accepting[0], offset, assignments
                    stack.pop()
                    if stack:
                        work.backtracks += 1
                    continue
                motif, target = step
                work.call()
                if motif.kind == "component":
                    work.components += 1
                    result = walk(self.components[motif.arg.decode("ascii")],
                                  offset, True, inherited + len(stack))
                    if result is None:
                        continue
                    _, end, inner = result
                    captures = tuple((motif.field + p, v) for p, v in inner)
                else:
                    end = endpoint(motif, text, offset, work)
                    if end is None:
                        continue
                    captures = ((motif.field, text[offset:end].decode("ascii")),) if motif.field else ()
                work.candidates += 1
                stack.append((target, end, assignments + captures, iter(nodes[target].edges)))
            return None

        result = walk(self.root, 0, False)
        return None if result is None else (result[0], materialize(result[2]))


def independent(rules, text, work):
    """Unshared procedural control. Only use disjoint or identical winners.

    Global canonical order is not generally equivalent to local precedence.
    No component calls in this control; same primitives and string fields.
    """
    for name, path in sorted(rules.items()):
        offset = 0
        assignments = []
        for motif in path:
            work.call()
            end = endpoint(motif, text, offset, work)
            if end is None:
                break
            work.candidates += 1
            if motif.field:
                assignments.append((motif.field, text[offset:end].decode("ascii")))
            offset = end
        else:
            if offset == len(text):
                record = materialize(tuple(assignments))
                if record is not None:
                    return name, record
    return None

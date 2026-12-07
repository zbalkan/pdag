"""REG03 pilot: exact semantic descriptor interning, independent continuations.

Keep the expanded Lowerer as the reference. This experiment shares immutable
IR objects, not graph states, candidate iterators, or capture values.
ASTs are parsed once per definition within a compilation. Capture-free
definitions are lowered once per effective option state, with logical
expansion-size and reference-depth checks retained at every call site.
"""
from types import MappingProxyType

from pir_inventory import Unsupported
from pir_ir import Lowerer, MAX_LOWER_DEPTH


class DescriptorPool:
    """Canonical descriptors with keys proportional to immediate arity."""
    def __init__(self):
        self._index = {}
        self._ids = {}
        self._entries = []

    def intern(self, op):
        # Children have already been interned. Identity keys are safe
        # because _entries retains a strong reference to each child.
        key = (op.kind, op.value, tuple(self._ids[id(c)] for c in op.children))
        index = self._index.get(key)
        if index is None:
            index = len(self._entries)
            self._index[key] = index
            self._ids[id(op)] = index
            self._entries.append(op)
        return self._entries[index]

    def freeze(self):
        return tuple(self._entries)


class InterningLowerer(Lowerer):
    def __init__(self, definitions, *, multiline=True):
        super().__init__(MappingProxyType(dict(definitions)), multiline=multiline)
        self.pool = DescriptorPool()
        self._trees = {}
        self._compiled_base = {}
        self._depths = []
        self.cache_hits = 0

    def tree(self, name):
        if name not in self._trees:
            self._trees[name] = super().tree(name)
        return self._trees[name]

    def rule(self, name, multiline=None):
        if multiline is None:
            multiline = self.multiline
        if name in self.active or len(self.active)>=64:
            raise Unsupported("reference cycle or depth")
        if name not in self.definitions:
            raise Unsupported("unknown reference")
        key = (name, multiline)
        cached = self._compiled_base.get(key)
        if cached is not None:
            op, cost, depth, height = cached
            # The definition namespace is immutable and cached definitions
            # completed all dependency checks before publication. Cyclic
            # dependencies cannot be hidden by a successful cached entry.
            if len(self.active)+depth>64:
                raise Unsupported("reference cycle or depth")
            if self._lower_depth + height > MAX_LOWER_DEPTH:
                raise Unsupported("combined lowering depth limit")
            if self._lower_peaks:
                self._lower_peaks[-1] = max(self._lower_peaks[-1], self._lower_depth + height)
            self._last_lower_height = height
            if cost>self.remaining:
                self.remaining=-1
                raise Unsupported("lowering size budget")
            self.remaining-=cost
            self.cache_hits+=1
        else:
            before, serial = self.remaining, self.serial
            self._depths.append(1)
            try:
                op = super().rule(name, multiline)
            finally:
                depth = self._depths.pop()
            # Capture-bearing definitions require occurrence-local slot
            # allocation; never reuse their whole compiled descriptor by name.
            if self.serial==serial:
                self._compiled_base[key]=(op,before-self.remaining,depth,self._last_lower_height)
        if self._depths:
            self._depths[-1]=max(self._depths[-1],depth+1)
        return op

    def make(self, kind, value=None, children=()):
        return self.pool.intern(super().make(kind,value,children))


def structure(root):
    """Count logical occurrences and retained unique operation objects.

    Traverse each unique object once, then count expanded occurrences
    bottom-up using the DAG. Do not unfold shared structures for metrics.
    """
    seen = {}
    pending = [(root, False)]
    sizes = {}
    while pending:
        op, ready = pending.pop()
        key = id(op)
        if key in sizes:
            continue
        if ready:
            sizes[key] = 1 + sum(sizes[id(c)] for c in op.children)
            continue
        seen[key] = op
        pending.append((op, True))
        pending.extend((c, False) for c in op.children if id(c) not in sizes)
    return sizes[id(root)], len(seen)

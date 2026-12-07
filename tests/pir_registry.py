"""REG03 pilot: exact semantic descriptor interning, independent continuations.

Keep the expanded Lowerer as the reference. This experiment shares immutable
IR objects, not graph states, candidate iterators, or capture values.
ASTs are parsed once per definition within a compilation. Lowering still
visits every occurrence (including all existing depth/size checks); do not
claim reference-expansion work has been eliminated.
"""
from pir_ir import Lowerer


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
        super().__init__(dict(definitions), multiline=multiline)
        self.pool = DescriptorPool()
        self._trees = {}

    def tree(self, name):
        if name not in self._trees:
            self._trees[name] = super().tree(name)
        return self._trees[name]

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

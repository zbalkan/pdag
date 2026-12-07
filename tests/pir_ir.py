"""PIR07 pilot: ASCII semantic IR, no graph or regex execution.

A deliberately narrow executable fragment: literal, class, scan, sequence,
ordered choice, capture, reference. Only single-character repetitions
are lowered; compound repetition, assertions and commitment are rejected.
Raw capture occurrences are distinct from project field merge semantics.
"""
from dataclasses import dataclass

from pir_inventory import Parser, Unsupported
from search_budget import NormalizationResourceError

ASCII = frozenset(range(128))
DIGIT = frozenset(range(48,58))
WORD = DIGIT | frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_")
SPACE = frozenset(b" \t\r\n\v\f")
HEX = DIGIT | frozenset(b"abcdefABCDEF")
PROPERTIES = {"d":DIGIT,"w":WORD,"s":SPACE,"h":HEX}
CONTROL = {"t":9,"n":10,"r":13,"f":12,"a":7,"e":27}


@dataclass(frozen=True, slots=True)
class Op:
    kind: str
    value: object = None
    children: tuple = ()


def character(node, multiline=True):
    if node.kind in ("literal","class_literal","escaped_literal"):
        c = node.value[-1]
        if ord(c) >= 128:
            raise Unsupported("non-ASCII literal")
        return frozenset((ord(c),))
    if node.kind == "control_escape":
        return frozenset((CONTROL[node.value[-1]],))
    if node.kind == "hex_escape":
        raw = node.value[2:]
        try:
            n = int(raw.strip("{}"),16)
        except ValueError as exc:
            raise Unsupported("invalid hex escape") from exc
        if n not in ASCII:
            raise Unsupported("non-ASCII hex escape")
        return frozenset((n,))
    if node.kind == "character_property":
        c = node.value[1:]
        if c.lower() not in PROPERTIES or len(c)!=1:
            raise Unsupported("unsupported property")
        mask = PROPERTIES[c.lower()]
        return ASCII-mask if c.isupper() else mask
    if node.kind == "dot":
        return ASCII if multiline else ASCII-{10}
    if node.kind == "character_class":
        parts = list(node.children)
        negate = bool(parts and parts[0].kind=="class_negation")
        if negate:
            parts.pop(0)
        mask = frozenset()
        i = 0
        while i<len(parts):
            first = character(parts[i])
            if (i+2<len(parts) and parts[i+1].kind=="class_literal"
                    and parts[i+1].value=="-"):
                last = character(parts[i+2])
                if len(first)!=1 or len(last)!=1 or min(first)>min(last):
                    raise Unsupported("unsupported range")
                mask |= frozenset(range(min(first),min(last)+1))
                i+=3
            else:
                mask |= first
                i+=1
        return ASCII-mask if negate else mask
    raise Unsupported("not a supported character predicate: "+node.kind)


class Lowerer:
    def __init__(self, definitions, *, multiline=True):
        self.definitions = definitions
        self.multiline = multiline
        self.serial = 0
        self.active = []
        self.remaining = 100_000

    def tree(self, name):
        return Parser(self.definitions[name]).parse()

    def rule(self, name, multiline=None):
        if multiline is None:
            multiline = self.multiline
        if name in self.active or len(self.active)>=64:
            raise Unsupported("reference cycle or depth")
        if name not in self.definitions:
            raise Unsupported("unknown reference")
        self.active.append(name)
        try:
            return self.lower(self.tree(name), multiline)
        finally:
            self.active.pop()

    def capture(self, field, conversion, child_factory):
        group = self.serial
        self.serial += 1
        return Op("capture",(group,field,conversion),(child_factory(),))

    @staticmethod
    def resolve_options(value):
        # Only m is implemented. Do not silently interpret i/x or other
        # syntax-profile switches as no-ops.
        if value not in ("m", "-m"):
            raise Unsupported("unsupported options: " + value)
        return value == "m"

    def lower(self,node,multiline):
        self.remaining -= 1
        if self.remaining<0:
            raise Unsupported("lowering size budget")
        kind=node.kind
        if kind=="sequence":
            children=[]
            for child in node.children:
                if child.kind=="options":
                    self.remaining -= 1
                    if self.remaining<0:
                        raise Unsupported("lowering size budget")
                    multiline=self.resolve_options(child.value)
                else:
                    children.append(self.lower(child,multiline))
            return Op(kind,children=tuple(children))
        if kind=="choice":
            # Unscoped option changes at an alternation boundary can change
            # how Ruby parses the remainder of the group. Defer those cases
            # rather than assuming options are branch-local.
            if any(c.kind=="options" for branch in node.children for c in branch.children):
                raise Unsupported("unscoped options in alternatives")
            return Op(kind,children=tuple(self.lower(c,multiline) for c in node.children))
        if kind=="scoped_options":
            return self.lower(node.children[0],self.resolve_options(node.value))
        if kind in ("group","unnamed_capture"):
            return self.lower(node.children[0],multiline)
        if kind=="named_capture":
            return self.capture(node.value,"string",lambda:self.lower(node.children[0],multiline))
        if kind=="reference":
            return self.rule(node.value,multiline)
        if kind=="reference_capture":
            return self.capture(node.children[0].value,node.children[1].value,
                                lambda:self.rule(node.value,multiline))
        if kind in ("repeat_greedy","repeat_lazy"):
            child=self.lower(node.children[0],multiline)
            if child.kind!="set":
                raise Unsupported("compound repetition")
            q=node.value
            if q in ("*","+","?"):
                lo,hi={"*":(0,None),"+":(1,None),"?":(0,1)}[q]
            else:
                bounds=q[1:-1].split(",")
                lo=int(bounds[0])
                hi=lo if len(bounds)==1 else int(bounds[1]) if bounds[1] else None
            if lo>100_000 or (hi is not None and (hi<lo or hi>100_000)):
                raise Unsupported("repetition bounds")
            return Op("scan",(child.value,lo,hi,kind=="repeat_lazy"))
        if kind in ("character_class","literal","escaped_literal","character_property",
                    "control_escape","hex_escape","dot"):
            return Op("set",character(node,multiline))
        if kind=="comment":
            return Op("sequence")
        raise Unsupported("unsupported semantics: "+kind)


@dataclass(slots=True)
class Budget:
    remaining: int = 100_000

    def tick(self):
        if self.remaining<=0:
            raise NormalizationResourceError("IR work limit")
        self.remaining-=1


def candidates(op,text,start,budget):
    budget.tick()
    if op.kind=="set":
        if start<len(text):
            budget.tick()
            if text[start] in op.value:
                yield start+1,()
    elif op.kind=="scan":
        mask,lo,hi,lazy=op.value
        end=start
        if lazy:
            # Yield as soon as the minimum has been met. A successful
            # continuation need not inspect the rest of the run.
            while True:
                if end-start>=lo:
                    budget.tick()
                    yield end,()
                if end==len(text) or (hi is not None and end-start>=hi):
                    break
                budget.tick()
                if text[end] not in mask:
                    break
                end+=1
        else:
            while end<len(text) and (hi is None or end-start<hi):
                budget.tick()
                if text[end] not in mask:
                    break
                end+=1
            for pos in range(end,start+lo-1,-1):
                budget.tick()
                yield pos,()
    elif op.kind=="choice":
        for child in op.children:
            yield from candidates(child,text,start,budget)
    elif op.kind=="capture":
        for end,inner in candidates(op.children[0],text,start,budget):
            yield end,((op.value,start,end),)+inner
    elif op.kind=="sequence":
        # Explicit continuation stack, not recursive sequence expansion.
        if not op.children:
            yield start,()
            return
        stack=[(0,(),iter(candidates(op.children[0],text,start,budget)))]
        while stack:
            index,prior,remaining=stack[-1]
            step=next(remaining,None)
            if step is None:
                stack.pop()
                continue
            end,raw=step
            joined=prior+raw
            if index+1==len(op.children):
                yield end,joined
            else:
                stack.append((index+1,joined,iter(candidates(op.children[index+1],text,end,budget))))
    else:
        raise ValueError("Invalid IR operation")


def fullmatch(op,text,budget=None):
    if not isinstance(text,bytes) or not text.isascii():
        raise ValueError("ASCII byte subject required")
    budget=Budget() if budget is None else budget
    for end,captures in candidates(op,text,0,budget):
        if end==len(text):
            return tuple(sorted(captures))
    return None

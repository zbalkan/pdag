"""PIR07 pilot: ASCII semantic IR, no graph or regex execution.

A deliberately narrow executable fragment: literal, class, scan, sequence,
ordered choice, capture, reference. Single-character scans, bounded optional groups, nonnullable capture-free
compound repetition, ASCII assertions and atomic commitment are lowered.
Capture-bearing repetitions beyond one and nullable compound loops are rejected.
Raw capture occurrences are distinct from project field merge semantics.
"""
from dataclasses import dataclass

from pir_inventory import Parser, Unsupported, contextual_reference_offsets
from search_budget import NormalizationResourceError

ASCII = frozenset(range(128))
DIGIT = frozenset(range(48,58))
WORD = DIGIT | frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_")
SPACE = frozenset(b" \t\r\n\v\f")
HEX = DIGIT | frozenset(b"abcdefABCDEF")
PROPERTIES = {"d":DIGIT,"w":WORD,"s":SPACE,"h":HEX}
CONTROL = {"t":9,"n":10,"r":13,"f":12,"a":7,"e":27}
# A combined syntax/reference nesting ceiling, independent of the
# existing reference count and expanded-node limits.
MAX_LOWER_DEPTH = 160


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
        if raw.startswith("{"):
            raise Unsupported("unsupported braced hex escape")
        try:
            n = int(raw,16)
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
    if node.kind == "posix_class":
        # The bundled UNIXPATH dependency requires this ASCII projection.
        # Other POSIX classes and non-ASCII semantics remain unqualified.
        if node.value == "[:alnum:]":
            return WORD - {95}
        raise Unsupported("unsupported POSIX class: "+node.value)
    if node.kind == "character_class":
        parts = list(node.children)
        negate = bool(parts and parts[0].kind=="class_negation")
        if negate:
            parts.pop(0)
        mask = frozenset()
        i = 0
        def class_atom(part):
            # Ruby interprets backspace inside a class, word boundary outside.
            if part.kind == "assertion" and part.value == r"\b":
                return frozenset((8,))
            return character(part)

        while i<len(parts):
            first = class_atom(parts[i])
            if (i+2<len(parts) and parts[i+1].kind=="class_literal"
                    and parts[i+1].value=="-"):
                last = class_atom(parts[i+2])
                if len(first)!=1 or len(last)!=1 or min(first)>min(last):
                    raise Unsupported("unsupported range")
                mask |= frozenset(range(min(first),min(last)+1))
                i+=3
            else:
                mask |= first
                i+=1
        return ASCII-mask if negate else mask
    raise Unsupported("not a supported character predicate: "+node.kind)


def minimum_width(op):
    if op.kind=="set":
        return 1
    if op.kind=="scan":
        return op.value[1]
    if op.kind in ("assert","look"):
        return 0
    if op.kind=="sequence":
        return sum(minimum_width(c) for c in op.children)
    if op.kind=="choice":
        return min(minimum_width(c) for c in op.children)
    if op.kind in ("capture","commit"):
        return minimum_width(op.children[0])
    if op.kind=="repeat":
        return op.value[0]*minimum_width(op.children[0])
    raise Unsupported("unknown minimum width")


def fixed_consuming_width(op):
    """Conservative fixed-width lookbehind fragment; no nested assertions."""
    if op.kind=="set":
        return 1
    if op.kind=="scan":
        _,lo,hi,_=op.value
        return lo if lo==hi else None
    if op.kind in ("sequence","choice"):
        widths=[fixed_consuming_width(c) for c in op.children]
        if any(w is None for w in widths):
            return None
        if op.kind=="sequence":
            return sum(widths)
        return widths[0] if widths and all(w==widths[0] for w in widths) else None
    if op.kind=="repeat":
        lo,hi,_=op.value
        width=fixed_consuming_width(op.children[0])
        return lo*width if lo==hi and width is not None else None
    return None


def has_capture(op):
    return op.kind=="capture" or any(has_capture(c) for c in op.children)


class Lowerer:
    def __init__(self, definitions, *, multiline=True):
        self.definitions = definitions
        self.multiline = multiline
        self.serial = 0
        self.active = []
        self.remaining = 100_000
        self._lower_depth = 0
        self._lower_peaks = []
        self._last_lower_height = 0

    def make(self, kind, value=None, children=()):
        return Op(kind,value,children)

    def tree(self, name):
        source = self.definitions[name]
        tree = Parser(source).parse()
        offsets = contextual_reference_offsets(source, tree)
        if offsets:
            raise Unsupported(f"{offsets[0]}: Grok reference in unsupported context")
        return tree

    def rule(self, name, multiline=None):
        if multiline is None:
            multiline = self.multiline
        if name in self.active or len(self.active)>=64:
            raise Unsupported("reference cycle or depth")
        if name not in self.definitions:
            raise Unsupported("unknown reference")
        self.active.append(name)
        start = self._lower_depth
        self._lower_peaks.append(start)
        try:
            return self.lower(self.tree(name), multiline)
        except RecursionError as exc:
            # Also fail closed if an embedding application provides a
            # smaller interpreter stack than the normal Python limit.
            raise Unsupported("interpreter recursion limit during lowering") from exc
        finally:
            peak = self._lower_peaks.pop()
            self._last_lower_height = peak - start
            if self._lower_peaks:
                self._lower_peaks[-1] = max(self._lower_peaks[-1], peak)
            self.active.pop()

    def capture(self, field, conversion, child_factory):
        group = self.serial
        self.serial += 1
        return self.make("capture",(group,field,conversion),(child_factory(),))

    @staticmethod
    def resolve_options(value):
        # Only m is implemented. Do not silently interpret i/x or other
        # syntax-profile switches as no-ops.
        if value not in ("m", "-m"):
            raise Unsupported("unsupported options: " + value)
        return value == "m"

    def lower(self,node,multiline):
        if self._lower_depth >= MAX_LOWER_DEPTH:
            raise Unsupported("combined lowering depth limit")
        self._lower_depth += 1
        if self._lower_peaks:
            self._lower_peaks[-1] = max(self._lower_peaks[-1], self._lower_depth)
        try:
            return self._lower(node,multiline)
        finally:
            self._lower_depth -= 1

    def _lower(self,node,multiline):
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
            return self.make(kind,children=tuple(children))
        if kind=="choice":
            # Unscoped option changes at an alternation boundary can change
            # how Ruby parses the remainder of the group. Defer those cases
            # rather than assuming options are branch-local.
            if any(c.kind=="options" for branch in node.children for c in branch.children):
                raise Unsupported("unscoped options in alternatives")
            return self.make(kind,children=tuple(self.lower(c,multiline) for c in node.children))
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
        if kind=="assertion":
            if node.value not in ("^","$",r"\A",r"\z",r"\Z",r"\b",r"\B"):
                raise Unsupported("unsupported assertion: "+node.value)
            return self.make("assert",node.value)
        if kind in ("lookahead","negative_lookahead","lookbehind","negative_lookbehind"):
            child=self.lower(node.children[0],multiline)
            if has_capture(child):
                raise Unsupported("capture-bearing lookaround")
            width=None
            if kind.endswith("lookbehind"):
                width=fixed_consuming_width(child)
                if width is None:
                    raise Unsupported("non-fixed-width lookbehind")
            return self.make("look",(kind.startswith("negative_"),width),(child,))
        if kind=="atomic":
            return self.make("commit",children=(self.lower(node.children[0],multiline),))
        if kind in ("repeat_greedy","repeat_lazy","repeat_possessive"):
            q=node.value
            # Ruby treats certain suffixes after braces as nested
            # quantifiers rather than PCRE-style greediness modifiers.
            # Do not silently lower those unqualified forms.
            if q.startswith("{") and (kind=="repeat_possessive" or
                    (kind=="repeat_lazy" and "," not in q)):
                raise Unsupported("unqualified braced quantifier suffix")
            child=self.lower(node.children[0],multiline)
            if q in ("*","+","?"):
                lo,hi={"*":(0,None),"+":(1,None),"?":(0,1)}[q]
            else:
                bounds=q[1:-1].split(",")
                lo=int(bounds[0])
                hi=lo if len(bounds)==1 else int(bounds[1]) if bounds[1] else None
            if lo>100_000 or (hi is not None and (hi<lo or hi>100_000)):
                raise Unsupported("repetition bounds")
            lazy=kind=="repeat_lazy"
            if child.kind=="set":
                result=self.make("scan",(child.value,lo,hi,lazy))
            else:
                if hi!=0 and hi!=1 and (minimum_width(child)==0 or has_capture(child)):
                    raise Unsupported("nullable or capture-bearing compound repetition")
                result=self.make("repeat",(lo,hi,lazy),(child,))
            return self.make("commit",children=(result,)) if kind=="repeat_possessive" else result
        if kind in ("character_class","literal","escaped_literal","character_property",
                    "control_escape","hex_escape","dot"):
            return self.make("set",character(node,multiline))
        if kind=="comment":
            return self.make("sequence")
        raise Unsupported("unsupported semantics: "+kind)


@dataclass(slots=True)
class Budget:
    remaining: int = 100_000

    def tick(self):
        if self.remaining<=0:
            raise NormalizationResourceError("IR work limit")
        self.remaining-=1


def assertion(kind,text,start):
    n=len(text)
    if kind==r"\A":
        return start==0
    if kind==r"\z":
        return start==n
    if kind=="^":
        return start==0 or (start<n and text[start-1]==10)
    if kind=="$":
        return start==n or text[start]==10
    if kind==r"\Z":
        return start==n or (start==n-1 and text[start]==10)
    boundary=(start>0 and text[start-1] in WORD)!=(start<n and text[start] in WORD)
    return boundary if kind==r"\b" else not boundary


def repeated(op,text,start,budget):
    lo,hi,lazy=op.value
    child=op.children[0]

    def remaining(count,offset):
        return iter(()) if hi is not None and count>=hi else iter(_candidates(child,text,offset,budget))

    stack=[(0,start,(),remaining(0,start),False)]
    while stack:
        count,offset,raw,rest,entered=stack[-1]
        if not entered:
            stack[-1]=(count,offset,raw,rest,True)
            budget.tick()
            if lazy and count>=lo:
                yield offset,raw
        step=next(rest,None)
        if step is not None:
            end,inner=step
            stack.append((count+1,end,raw+inner,remaining(count+1,end),False))
            continue
        if not lazy and count>=lo:
            budget.tick()
            yield offset,raw
        stack.pop()


def _candidates(op,text,start,budget):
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
    elif op.kind=="assert":
        if assertion(op.value,text,start):
            yield start,()
    elif op.kind=="look":
        negative,width=op.value
        offset=start if width is None else start-width
        found=False
        if offset>=0:
            for end,_ in _candidates(op.children[0],text,offset,budget):
                if width is None or end==start:
                    found=True
                    break
        if found!=negative:
            yield start,()
    elif op.kind=="commit":
        first=next(_candidates(op.children[0],text,start,budget),None)
        if first is not None:
            yield first
    elif op.kind=="repeat":
        yield from repeated(op,text,start,budget)
    elif op.kind=="choice":
        for child in op.children:
            yield from _candidates(child,text,start,budget)
    elif op.kind=="capture":
        for end,inner in _candidates(op.children[0],text,start,budget):
            yield end,((op.value,start,end),)+inner
    elif op.kind=="sequence":
        # Explicit continuation stack, not recursive sequence expansion.
        if not op.children:
            yield start,()
            return
        # The list belongs to this generator invocation. Each frame owns
        # only a rollback checkpoint; snapshots escape only at yields.
        joined=[]
        stack=[(0,0,iter(_candidates(op.children[0],text,start,budget)))]
        while stack:
            index,checkpoint,remaining=stack[-1]
            del joined[checkpoint:]
            step=next(remaining,None)
            if step is None:
                stack.pop()
                continue
            end,raw=step
            joined.extend(raw)
            if index+1==len(op.children):
                yield end,tuple(joined)
            else:
                stack.append((index+1,len(joined),iter(_candidates(op.children[index+1],text,end,budget))))
    else:
        raise ValueError("Invalid IR operation")


def candidates(op,text,start,budget):
    """Translate host stack exhaustion at the candidate-stream boundary."""
    try:
        yield from _candidates(op,text,start,budget)
    except RecursionError as exc:
        raise NormalizationResourceError("IR recursion limit") from exc


def fullmatch(op,text,budget=None):
    if not isinstance(text,bytes) or not text.isascii():
        raise ValueError("ASCII byte subject required")
    budget=Budget() if budget is None else budget
    for end,captures in candidates(op,text,0,budget):
        if end==len(text):
            return tuple(sorted(captures))
    return None

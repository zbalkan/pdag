"""PIR05: structural inventory, not a regex validator or executable IR.

Read Grok source directly. Preserve reference occurrences, nesting,
quantifier attachment and source offsets. Unknown syntax is reported,
never silently interpreted as a literal. Dialect validity is a separate
native-oracle observation. No production PCRE2 parser is imported.
"""
from collections import Counter
from dataclasses import dataclass
from graphlib import TopologicalSorter
from pathlib import Path
import json
import re

REF = re.compile(r"%\{([A-Za-z0-9_]+)(?::([^}:]+)(?::([^}:]+))?)?\}")
NAMED = re.compile(r"\(\?(?:P?<([^<>=!\s]+)>|'([^'\s]+)')")
OPTIONS = re.compile(r"\(\?([imxasdu-]+)([:)])")
REPEAT = re.compile(r"\{(\d+)(?:,(\d*))?\}")
GROUPS = {"(?:":"group", "(?=":"lookahead", "(?!":"negative_lookahead",
          "(?<=":"lookbehind", "(?<!":"negative_lookbehind", "(?>":"atomic"}


@dataclass(frozen=True, slots=True)
class Expr:
    kind: str
    offset: int
    value: str = ""
    children: tuple = ()


class Unsupported(ValueError):
    pass


class Parser:
    def __init__(self, source):
        self.s = source
        self.i = 0
        self.reference_offsets = set()

    def fail(self, why):
        raise Unsupported(f"{self.i}: {why}")

    def peek(self):
        return self.s[self.i:self.i+1]

    def escape(self):
        start = self.i
        self.i += 1
        c = self.peek()
        if not c:
            self.fail("trailing escape")
        self.i += 1
        kind = "escaped_literal"
        if c in "dDwWsShH":
            kind = "character_property"
        elif c in "bBAzZG":
            kind = "assertion"
        elif c in "pP":
            kind = "character_property"
            if self.peek() == "{":
                end = self.s.find("}", self.i+1)
                if end < 0:
                    self.fail("unclosed property")
                self.i = end+1
        elif c == "x":
            kind = "hex_escape"
            if self.peek() == "{":
                end = self.s.find("}", self.i+1)
                if end < 0:
                    self.fail("unclosed hexadecimal escape")
                self.i = end+1
            else:
                m = re.match(r"[0-9a-fA-F]{1,2}", self.s[self.i:])
                if m:
                    self.i += m.end()
        elif c in "123456789kg":
            kind = "capture_dependency"
            if self.peek() in ("<", "'"):
                close = ">" if self.peek() == "<" else "'"
                end = self.s.find(close, self.i+1)
                if end < 0:
                    self.fail("unclosed capture reference")
                self.i = end+1
            elif c.isdigit():
                while self.peek() and self.peek() in "0123456789":
                    self.i += 1
        elif c in "tnrfae":
            kind = "control_escape"
        elif c.isalnum():
            kind = "other_escape"
        return Expr(kind,start,self.s[start:self.i])

    def charclass(self, depth):
        if depth > 64:
            self.fail("class nesting limit")
        start = self.i
        self.i += 1
        children = []
        if self.peek() == "^":
            children.append(Expr("class_negation",self.i,"^"))
            self.i += 1
        if self.peek() == "]":
            children.append(Expr("class_literal",self.i,"]"))
            self.i += 1
        while self.peek() and self.peek() != "]":
            if self.peek() == "\\":
                escaped = self.escape()
                children.append(escaped)
            elif self.s.startswith("[:",self.i):
                end = self.s.find(":]",self.i+2)
                if end < 0:
                    self.fail("unclosed POSIX class")
                children.append(Expr("posix_class",self.i,self.s[self.i:end+2]))
                self.i = end+2
            elif self.peek() == "[":
                children.append(self.charclass(depth+1))
            elif self.s.startswith("&&",self.i):
                children.append(Expr("class_intersection",self.i,"&&"))
                self.i += 2
            else:
                children.append(Expr("class_literal",self.i,self.peek()))
                self.i += 1
        if self.peek() != "]":
            self.fail("unclosed class")
        self.i += 1
        return Expr("character_class",start,self.s[start:self.i],tuple(children))

    def atom(self, depth):
        start = self.i
        c = self.peek()
        if self.s.startswith("%{",start):
            m = REF.match(self.s,start)
            if not m:
                self.fail("invalid Grok reference")
            self.reference_offsets.add(start)
            self.i = m.end()
            return Expr("reference_capture" if m[2] else "reference",start,m[1],
                        (Expr("field",start,m[2]),Expr("conversion",start,m[3] or "string")) if m[2] else ())
        if c == "[":
            return self.charclass(depth+1)
        if c == "\\":
            return self.escape()
        if c == "(":
            if self.s.startswith("(?#",start):
                end = self.s.find(")",start+3)
                if end < 0:
                    self.fail("unclosed comment")
                self.i = end+1
                return Expr("comment",start,self.s[start:self.i])
            named = NAMED.match(self.s,start)
            option = OPTIONS.match(self.s,start)
            value = ""
            if named:
                # The pinned Ruby dialect rejects Python-style named groups.
                if self.s.startswith("(?P<",start):
                    self.fail("unsupported Python-style named group")
                kind,value = "named_capture",named[1] or named[2]
                self.i = named.end()
            elif option:
                value = option[1]
                self.i = option.end()
                if option[2] == ")":
                    return Expr("options",start,value)
                kind = "scoped_options"
            else:
                for opener,kind in GROUPS.items():
                    if self.s.startswith(opener,start):
                        self.i += len(opener)
                        break
                else:
                    if self.s.startswith(("(?","(*"),start):
                        self.fail("unrecognised group opener")
                    kind = "unnamed_capture"
                    self.i += 1
            child = self.expression(depth+1)
            if self.peek() != ")":
                self.fail("unclosed group")
            self.i += 1
            return Expr(kind,start,value,(child,))
        if c in "*+?":
            self.fail("orphan quantifier")
        self.i += 1
        return Expr({".":"dot","^":"assertion","$":"assertion","{":"brace_literal",
                     "}":"brace_literal","]":"bracket_literal"}.get(c,"literal"),start,c)

    def sequence(self, depth):
        start = self.i
        parts = []
        while self.peek() and self.peek() not in "|)":
            atom = self.atom(depth)
            q = self.peek()
            if q in ("*","+","?"):
                self.i += 1
            elif q == "{":
                match = REPEAT.match(self.s,self.i)
                if match:
                    q = match[0]
                    self.i = match.end()
                else:
                    q = ""
            else:
                q = ""
            if q:
                suffix = self.peek()
                mode = "greedy"
                if suffix in ("?","+"):
                    mode = "lazy" if suffix == "?" else "possessive"
                    self.i += 1
                atom = Expr("repeat_"+mode,atom.offset,q,(atom,))
            parts.append(atom)
        return Expr("sequence",start,children=tuple(parts))

    def expression(self, depth=0):
        if depth > 64:
            self.fail("group nesting limit")
        start = self.i
        parts = [self.sequence(depth)]
        while self.peek() == "|":
            self.i += 1
            parts.append(self.sequence(depth))
        return parts[0] if len(parts)==1 else Expr("choice",start,children=tuple(parts))

    def parse(self):
        result = self.expression()
        if self.i != len(self.s):
            self.fail("unexpected closing token")
        # Grok expands source text before regex interpretation. Do not
        # silently treat a token hidden by a class, comment, escape or
        # other lexical context as a literal. Such contexts require an
        # independently qualified source expansion implementation.
        for match in re.finditer(r"%\{", self.s):
            if match.start() not in self.reference_offsets:
                raise Unsupported(f"{match.start()}: Grok reference in unsupported context")
        return result


def visit(tree):
    yield tree
    for child in tree.children:
        yield from visit(child)


def load(root):
    definitions = {}
    locations = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(p.startswith(".") for p in path.relative_to(root).parts):
            continue
        for line_no,line in enumerate(path.read_text(encoding="utf-8-sig").split("\n"),1):
            line = line.rstrip("\r").lstrip(" \t")
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"([A-Za-z0-9_]+)[ \t]+(.+)",line)
            if not match:
                raise ValueError(f"{path}:{line_no}: malformed definition")
            name,body = match.groups()
            if name in definitions:
                raise ValueError(f"{path}:{line_no}: duplicate {name}")
            definitions[name] = body
            locations[name] = f"{path.relative_to(root)}:{line_no}"
    return definitions,locations


def inventory(root):
    definitions,locations = load(root)
    trees,errors,dependencies,direct,counts = {},{},{},{},{}
    for name,body in definitions.items():
        try:
            tree = Parser(body).parse()
        except Unsupported as exc:
            errors[name] = str(exc)
            dependencies[name] = set()
            direct[name] = {"unparsed"}
            continue
        trees[name] = tree
        nodes = tuple(visit(tree))
        dependencies[name] = {n.value for n in nodes if n.kind.startswith("reference")}
        counts[name] = Counter(n.kind for n in nodes)
        direct[name] = set(counts[name])
    missing = {n: sorted(d-definitions.keys()) for n,d in dependencies.items() if d-definitions.keys()}
    if missing:
        raise ValueError(f"Unresolved references: {missing}")
    transitive = {}
    for name in TopologicalSorter(dependencies).static_order():
        transitive[name] = direct[name].union(*(transitive[d] for d in dependencies[name]))
    # Inventory only: not a claim that any node has implemented IR semantics.
    # A narrow initial lowering candidate excludes contextual/commitment
    # semantics, nontrivial escapes and groups that change option state.
    deferred = {"unparsed","lookahead","negative_lookahead","lookbehind","negative_lookbehind",
                "atomic","assertion","options","scoped_options","capture_dependency","other_escape",
                "repeat_possessive","posix_class","class_intersection","brace_literal","bracket_literal"}
    rows = {name:{"source":locations[name],"parsed":name in trees,
                 "direct":sorted(direct[name]),"transitive":sorted(transitive[name]),
                 "references":sorted(dependencies[name]),"deferred":sorted(transitive[name]&deferred),
                 "diagnostic":errors.get(name)} for name in sorted(definitions)}
    return {"definitions":len(definitions),"parsed":len(trees),"unparsed":errors,
            "direct_definitions":dict(Counter(k for v in direct.values() for k in v)),
            "transitive_definitions":dict(Counter(k for v in transitive.values() for k in v)),
            "node_occurrences":dict(sum(counts.values(),Counter())),
            "initial_fragment_candidates":sum(not row["deferred"] for row in rows.values()),
            "rows":rows}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]/"patterns"
    print("PIR_INVENTORY "+json.dumps(inventory(root),sort_keys=True),flush=True)

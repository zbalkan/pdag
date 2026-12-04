"""Deterministic Grok definition loading and dependency classification."""
import logging
import re
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from grok_rule_compiler import _REFERENCE, _NATIVE, _class_end, _escape_end, _field_path

_MAX_DEPTH = 64
_MAX_SOURCE = 1_000_000


def _references(body):
    """Scan references and captures outside regex lexical islands."""
    dependencies = []
    captured = False
    i = 0
    while i < len(body):
        if body[i] == "\\":
            i = _escape_end(body, i, in_class=True)
        elif body[i] == "[":
            i = _class_end(body, i)
        elif body.startswith("(?#", i):
            end = body.find(")", i + 3)
            if end < 0:
                raise ValueError("Unterminated regex comment")
            i = end + 1
        elif body.startswith("%{", i):
            match = _REFERENCE.match(body, i)
            if match is None:
                raise ValueError("Invalid Grok reference")
            name, field, conversion = match.groups()
            if field is not None:
                _field_path(field)
                captured = True
            if conversion not in (None, "string", "int", "float"):
                raise ValueError("Unsupported field conversion")
            dependencies.append(name)
            i = match.end()
        elif (match := _NATIVE.match(body, i)) is not None:
            _field_path(match[1] or match[2])
            captured = True
            i = match.end()
        else:
            i += 1
    return dependencies, captured


class RuleLoader:
    """Load definitions, reject invalid dependencies and classify captures."""

    def __init__(self, pattern_dir: str, verbose: bool = True):
        self.pattern_dir = Path(pattern_dir)
        self.verbose = verbose
        self.patterns_raw: dict[str, str] = {}
        self.dependency_graph: dict[str, tuple[str, ...]] = {}
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def load(self) -> tuple[dict[str, str], dict[str, str]]:
        self.patterns_raw.clear()
        self.dependency_graph.clear()
        self.errors.clear()
        self.warnings.clear()
        self._load_files()
        if self.errors:
            return {}, {}
        captures = {}
        occurrences = {}
        for name, body in self.patterns_raw.items():
            try:
                refs, captures[name] = _references(body)
            except ValueError as exc:
                self.errors.append(f"{name}: {exc}")
                continue
            occurrences[name] = refs
            self.dependency_graph[name] = tuple(dict.fromkeys(refs))
            for dep in self.dependency_graph[name]:
                if dep not in self.patterns_raw:
                    self.errors.append(f"{name}: undefined reference {dep}")
        if self.errors:
            return {}, {}
        try:
            order = tuple(TopologicalSorter(self.dependency_graph).static_order())
        except CycleError as exc:
            self.errors.append("Cyclic dependency detected: " + " -> ".join(exc.args[1]))
            return {}, {}
        complexity = {}
        depths = {}
        sizes = {}
        for name in order:
            refs = self.dependency_graph[name]
            complexity[name] = captures[name] or any(complexity[dep] for dep in refs)
            depths[name] = 1 + max((depths[dep] for dep in refs), default=0)
            # Bound expanded definition text before recursive compilation.
            # Count repeated references, not only unique dependency edges.
            # The compiler separately enforces the exact rewritten size.
            sizes[name] = len(self.patterns_raw[name]) + sum(sizes[dep] for dep in occurrences[name])
            if depths[name] > _MAX_DEPTH or sizes[name] > _MAX_SOURCE:
                self.errors.append(f"{name}: dependency expansion limit exceeded")
                return {}, {}
        base = {name: body for name, body in self.patterns_raw.items() if not complexity[name]}
        complex_ = {name: body for name, body in self.patterns_raw.items() if complexity[name]}
        logging.info("Classification complete: %d base patterns, %d complex patterns",
                     len(base), len(complex_))
        return base, complex_

    def _load_files(self):
        if not self.pattern_dir.is_dir():
            self.errors.append(f"Pattern directory not found: {self.pattern_dir}")
            return
        origins = {}
        try:
            for file in sorted(self.pattern_dir.rglob("*")):
                relative = file.relative_to(self.pattern_dir)
                if any(part.startswith(".") for part in relative.parts) or not file.is_file():
                    continue
                with file.open(encoding="utf-8-sig") as stream:
                    for lineno, line in enumerate(stream, 1):
                        line = line.rstrip("\r\n")
                        line = line.lstrip(" \t")
                        if not line or line.startswith("#"):
                            continue
                        location = f"{relative}:{lineno}"
                        parts = re.split(r"[ \t]+", line, maxsplit=1)
                        if (len(parts) != 2 or not parts[1] or
                                not re.fullmatch(r"[A-Za-z0-9_]+", parts[0])):
                            self.errors.append(f"{location}: malformed definition")
                            continue
                        name, body = parts
                        if name in origins:
                            self.errors.append(f"{location}: duplicate pattern {name} (first at {origins[name]})")
                            continue
                        origins[name] = location
                        self.patterns_raw[name] = body
        except (OSError, UnicodeError) as exc:
            self.errors.append(f"Error reading definitions: {exc}")

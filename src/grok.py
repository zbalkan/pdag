import logging
import pcre2
import re
import networkx as nx
from pathlib import Path

class GrokTypeBuilder:
    def __init__(self, pattern_dir: str, verbose: bool = True):
        self.pattern_dir: Path = Path(pattern_dir)
        self.verbose: bool = verbose
        self.patterns_raw: dict[str, str] = {}
        self.dependency_graph = nx.DiGraph()
        self.type_registry: dict[str, dict] = {}
        self.errors = []
        self.warnings = []

    def build_registry(self) -> tuple[dict[str, dict] | None, set[str] | None]:
        self.__load_patterns()
        if self.errors:
            logging.error("Aborting build due to previous errors.")
            return None, None

        self.__analyze_dependencies()
        self.__classify_patterns()
        self.__compile_base_types()
        return self.type_registry, self.complex_types

    def __load_patterns(self) -> None:
        logging.debug(f"Checking {self.pattern_dir.absolute()}...")
        if not self.pattern_dir.exists():
            msg = f"Pattern directory not found: {self.pattern_dir}"
            logging.error(msg)
            self.errors.append(msg)
            return
        logging.debug(f"Scanning directory: {self.pattern_dir}")
        for file in self.pattern_dir.glob("**/*"):
            logging.debug(f"Reading file: {file}")
            try:
                with open(file, encoding="utf-8") as f:
                    for line_num, line in enumerate(f, start=1):
                        original_line = line.rstrip("\n")
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        parts = line.split(None, 1)
                        if len(parts) != 2:
                            msg = f"Malformed line {line_num} in {file.name}: {original_line}"
                            logging.warning(msg)
                            self.warnings.append(msg)
                            continue
                        name, body = parts
                        if name in self.patterns_raw:
                            msg = f"Duplicate pattern '{name}' found in {file.name}"
                            logging.warning(msg)
                            self.warnings.append(msg)
                        self.patterns_raw[name] = body
                        logging.debug(f"Loaded pattern {name} = {body}")
            except Exception as e:
                msg = f"Error reading file {file}: {e}"
                logging.error(msg)
                self.errors.append(msg)

    def __analyze_dependencies(self) -> None:
        ref_re = pcre2.compile(r"%\{([A-Za-z0-9_]+)")
        for name, body in self.patterns_raw.items():
            self.dependency_graph.add_node(name)
            deps = ref_re.findall(body)
            for dep in deps:
                self.dependency_graph.add_edge(name, dep)
            if deps:
                logging.debug(f"Pattern {name} depends on {deps}")
            else:
                logging.debug(f"Pattern {name} has no dependencies")

        # Detect undefined references
        defined = set(self.patterns_raw.keys())
        for name, deps in self.dependency_graph.adj.items():
            for dep in deps:
                if dep not in defined:
                    msg = f"Undefined dependency: {name} → {dep}"
                    logging.warning(msg)
                    self.warnings.append(msg)

        # Detect cycles
        try:
            cycles = list(nx.simple_cycles(self.dependency_graph))
            if cycles:
                for cycle in cycles:
                    msg = f"Cyclic reference detected: {' -> '.join(cycle)}"
                    logging.error(msg)
                    self.errors.append(msg)
        except Exception as e:
            msg = f"Cycle detection failed: {e}"
            logging.error(msg)
            self.errors.append(msg)

    def __classify_patterns(self) -> None:
        """
        Classify patterns into base, alias→base, or complex types.
        Alias→complex patterns are marked as complex to be handled in PDAG builder.
        """
        self.base_types, self.complex_types = set(), set()

        for name, body in self.patterns_raw.items():
            try:
                deps = list(self.dependency_graph.successors(name))
            except nx.NetworkXError:
                deps = []
                msg = f"Pattern {name} missing from dependency graph; treating as base."
                logging.warning(msg)
                self.warnings.append(msg)

            # Extract %{NAME} references (ignore field tags)
            deps = pcre2.findall(r"%\{([A-Za-z0-9_]+)(?::[^\}]*)?\}", body)
            body_stripped = body.strip()

            # Case 1: No dependencies ⇒ atomic regex (base)
            if not deps:
                self.base_types.add(name)
                logging.debug(f"{name} classified as BASE (no dependencies)")
                continue

            # Case 2: Single dependency and pure alias pattern
            if len(deps) == 1 and body_stripped == f"%{{{deps[0]}}}":
                # Check if the target dependency is base or complex
                target = deps[0]
                if target in self.base_types:
                    self.base_types.add(name)
                    logging.debug(f"{name} classified as ALIAS→BASE (of {target})")
                else:
                    self.complex_types.add(name)
                    logging.debug(f"{name} classified as ALIAS→COMPLEX (of {target})")
                continue

            # Case 3: Anything else ⇒ complex pattern
            self.complex_types.add(name)
            logging.debug(f"{name} classified as COMPLEX (multiple or structured dependencies)")

        # Summary logging
        logging.info(f"Base types: {len(self.base_types)}, Complex patterns: {len(self.complex_types)}")

    def __is_pure_alias(self, name: str) -> str | None:
        body = self.patterns_raw[name].strip()
        m = pcre2.fullmatch(r"%\{([A-Za-z0-9_]+)\}", body)
        return str(m.group(1)) if m else None

    def __ultimately_base(self, target: str, seen=None) -> bool:
        if seen is None:
            seen = set()
        if target in seen:
            return False  # cycle => not base
        seen.add(target)
        body = self.patterns_raw.get(target, "")
        # Has any %{...} token?
        deps = pcre2.findall(r"%\{([A-Za-z0-9_]+)", body)
        if not deps:
            return True  # target is atomic (base)
        # If it’s a pure alias, follow it; otherwise it's complex
        alias_to = self.__is_pure_alias(target)
        return self.__ultimately_base(alias_to, seen) if alias_to else False

    def __compile_base_types(self) -> None:
        for name in self.base_types:
            raw_body = self.patterns_raw[name]
            compiled = None

            # 1️⃣ Resolve nested %{TYPE} references recursively
            resolved_body = self.__resolve_pattern(name)
            if not resolved_body:
                msg = f"Failed to resolve {name}"
                logging.warning(msg)
                self.warnings.append(msg)
                continue

            # 2️⃣ Normalize PCRE constructs AFTER resolution
            safe_body = pcre2.sub(r"\\h", r"[ \t]", resolved_body)
            safe_body = pcre2.sub(r"\(\?<([A-Za-z0-9_]+)>", r"(?P<\1>", safe_body)

            # 3️⃣ Normalize pseudo-named groups (like (?<[rails][controller]>...))
            safe_body = self.__normalize_pseudo_named_groups(safe_body)

            # 4️⃣ Compile pattern
            try:
                compiled = pcre2.compile(safe_body)
            except Exception as e1:
                msg = f"[{name}] Regex compile failed: {e1}. Retrying with raw body..."
                logging.warning(msg)
                self.warnings.append(msg)
                try:
                    compiled = pcre2.compile(rf"{resolved_body}")
                except Exception as e2:
                    msg = f"[{name}] Regex compile error: {e2}"
                    logging.error(msg)
                    self.errors.append(msg)
                    continue


            # 5️⃣ Store result
            self.type_registry[name] = {
                "name": name,
                "regex": resolved_body,
                "compiled": compiled
            }
            logging.debug(f"Compiled base pattern {name}")

    def __normalize_pseudo_named_groups(self, pattern: str) -> str:
        # Convert (?<[rails][controller][class]>[^#]+)
        # → (?P<rails_controller_class>[^#]+)
        group_re = pcre2.compile(r"\(\?<(\[[^\]]+\](?:\[[^\]]+\])*)>(.*?)\)")
        def repl(m):
            raw_name, inner = m.groups()
            norm_name = raw_name.strip('[]').replace('][', '_').replace('[', '').replace(']', '')
            return f"(?P<{norm_name}>{inner})"
        return group_re.sub(repl, pattern)

    def __resolve_pattern(self, name: str, seen: set[str] | None = None) -> str | None:
        """Recursively resolve %{NAME} references to their final regex bodies.
        Expands aliases, prevents infinite recursion, and substitutes safely."""
        if seen is None:
            seen = set()

        if name in seen:
            msg = f"Cyclic resolution detected in {name}"
            logging.error(msg)
            self.errors.append(msg)
            return None
        seen.add(name)

        body = self.patterns_raw.get(name)
        if not body:
            msg = f"Pattern {name} not found during resolution"
            logging.warning(msg)
            self.warnings.append(msg)
            return None

        # Match %{NAME} and %{NAME:field} references
        refs = pcre2.findall(r"%\{([A-Za-z0-9_]+)(?::[^\}]*)?\}", body)
        if not refs:
            return body  # already atomic regex

        for ref in refs:
            sub = self.__resolve_pattern(ref, seen)
            if not sub:
                msg = f"Unresolved reference {ref} in {name}"
                logging.warning(msg)
                self.warnings.append(msg)
                continue

            # Safe substitution: use compiled pattern and lambda
            # using re.escape for literal substitution safety
            escape = re.escape(ref)
            pattern_ref = pcre2.compile(rf"%\{{{escape}(?::[^\}}]*)?\}}")
            body = pattern_ref.sub(lambda m: f"(?:{sub})", body)

        return body

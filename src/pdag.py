import networkx as nx
import pcre2
from typing import Callable, Optional

ParserFunc = Callable[[str, int], Optional[tuple[str, int]]]


def regex_parser(pattern: pcre2.Pattern) -> ParserFunc:
    """
    Factory returning a parser function wrapping a compiled pcre2 regex.
    Equivalent to liblognorm’s static parser table entries.
    """
    def _parser(text: str, pos: int):
        # Skip leading whitespace for token separation (liblognorm does similar normalization)
        while pos < len(text) and text[pos].isspace():
            pos += 1
        m = pattern.match(text[pos:])
        if not m:
            return None
        return m.group(0), pos + m.end()
    return _parser


class PDAG:
    """
    Parse DAG equivalent to liblognorm’s ln_pdag structure.
    Each node represents a parsing state; each edge represents a transition
    driven by a parser function derived from the type registry.

    Deviations from liblognorm:
    - Uses dynamic Python function bindings instead of C static dispatch.
    - Uses networkx for DAG representation instead of in-memory structs.
    - Uses PCRE2 compiled patterns instead of custom matcher objects.
    """

    def __init__(self, type_registry: dict[str, pcre2.Pattern],
                 complex_patterns: dict[str, str]):
        """
        Construct a PDAG directly from Grok type registry and complex Grok patterns.

        Args:
            type_registry: Dict[str, pcre2.Pattern] of compiled base types.
            complex_patterns: Dict[str, str] of Grok-style complex rules.
        """
        self.graph = nx.DiGraph()
        self.start = "__START__"
        self.graph.add_node(self.start, is_terminal=False)

        # 1️⃣ Build ephemeral parser registry (runtime equivalent of liblognorm’s static parser table)
        _registry = {name: regex_parser(p) for name, p in type_registry.items()}

        # 2️⃣ Temporary cache for node reuse (short-lived, local only)
        build_cache: dict[str, str] = {}

        # 3️⃣ Build PDAG edges from complex Grok patterns
        for rule_name, rule_body in complex_patterns.items():
            sequence = self._parse_rule_to_sequence(rule_body)
            self.__add_rule(rule_name, sequence, _registry, build_cache)

        # 4️⃣ Discard caches after build
        build_cache.clear()
        del build_cache
        del _registry

        # 5️⃣ Finalize graph: mark immutable, ready for normalization
        self.graph.graph["finalized"] = True

    def _parse_rule_to_sequence(self, body: str) -> list[dict[str, str]]:
        """
        Convert a Grok-like rule body into a list of token definitions.

        Example:
            '%{WORD:user} from %{IPV4:src_ip}'
        Returns:
            [{'type': 'WORD', 'field': 'user'}, {'type': 'IPV4', 'field': 'src_ip'}]
        """
        tokens = pcre2.findall(r"%\{([A-Za-z0-9_]+)(?::([A-Za-z0-9_\[\]]+))?\}", body)
        sequence = [{"type": t, "field": f if f else None} for t, f in tokens]
        return sequence

    def __add_rule(self, rule_name: str, sequence: list[dict[str, str]],
                   registry: dict[str, ParserFunc],
                   cache: dict[str, str]) -> None:
        """
        Build one PDAG path from a rule sequence.
        Uses temporary cache for node reuse during build.
        """
        node = self.start
        for token in sequence:
            tname = token.get("type")
            fname = token.get("field")

            if tname is None:
                raise ValueError(f"Failed to get value name from object: {token}")
            if fname is None:
                raise ValueError(f"Failed to get field name from object: {token}")
            
            parser_func = registry.get(tname)
            if not parser_func:
                raise ValueError(f"Unknown base type '{tname}' in rule {rule_name}")

            next_node = cache.get((node, fname or tname))
            if not next_node:
                next_node = f"{node}->{fname or tname}"
                cache[(node, fname or tname)] = next_node
                self.graph.add_node(next_node, is_terminal=False)
                self.graph.add_edge(node, next_node,
                                    parser_func=parser_func,
                                    field_name=fname)
            node = next_node

        self.graph.nodes[node]["is_terminal"] = True

    def normalize_rec(self, node: str, text: str,
                      pos: int = 0, result: Optional[dict] = None) -> Optional[dict]:
        """
        Recursive traversal of the PDAG.
        Returns structured log fields upon complete match.
        """
        if result is None:
            result = {}

        edges = list(self.graph.out_edges(node, data=True))
        if not edges:
            if self.graph.nodes[node].get("is_terminal") and pos == len(text):
                return result
            return None

        for _, next_node, data in edges:
            parser_func = data["parser_func"]
            field = data.get("field_name")

            parsed = parser_func(text, pos)
            if not parsed:
                continue

            token, new_pos = parsed
            new_result = result.copy()
            if field:
                new_result[field] = token

            res = self.normalize_rec(next_node, text, new_pos, new_result)
            if res:
                return res  # Success path found

        return None  # No valid path matched

    def normalize(self, text: str) -> Optional[dict]:
        """
        Entry point for log normalization.
        Equivalent to ln_normalize() in liblognorm.
        """
        return self.normalize_rec(self.start, text)

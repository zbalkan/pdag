import regex

class RegexSpecificity:
    def __init__(self, weights=None):
        # Default weights
        self.weights = weights or { "literal": 10, "bounded_group": 15, "anchor": 5, "quantifier_penalty": 20, "unbounded_alternation": 10, }

    def calculate_specificity(self, pattern: str) -> int:
        """Estimate specificity score for a regex pattern."""
        score = 0

        # Literal span: contiguous literal characters
        literal_spans = regex.findall(r'(?:[a-zA-Z0-9\-_\.]+)', pattern)
        score += len(''.join(literal_spans)) * self.weights["literal"]

        # Fixed-width bounded groups: {n}, {n,n}
        bounded = regex.findall(r'\{(\d+),(\d+)\}', pattern)
        for m, n in bounded:
            if m == n:
                score += self.weights["bounded_group"]

        # Anchors: ^ and $
        if pattern.startswith('^'):
            score += self.weights["anchor"]
        if pattern.endswith('$'):
            score += self.weights["anchor"]

        # Quantifier penalty: greedy *, +, ?, or open-ended {m,}
        quantifiers = len(regex.findall(r'(\*|\+|\?|\{\d+,\})', pattern))
        score -= quantifiers * self.weights["quantifier_penalty"]

        # Unbounded alternations (not in group): simple heuristic
        unbounded_alts = len(regex.findall(r'\|', pattern))
        score -= unbounded_alts * self.weights["unbounded_alternation"]

        return max(score, 1)  # Ensure priority is positive to avoid sort conflicts

class PriorityIndex:
    def __init__(self):
        self.spec_calc = RegexSpecificity()
        self._cache = {}

    def get(self, pattern: str) -> int:
        if pattern not in self._cache:
            self._cache[pattern] = self.spec_calc.calculate_specificity(pattern)
        return self._cache[pattern]

    def bulk_build(self, patterns: dict[str, str]) -> dict[str, int]:
        return {k: self.get(v) for k, v in patterns.items()}


# rule_loader.py
from pathlib import Path
import logging

def load_grok_patterns(directory: str) -> dict[str, str]:
    """
    Scans a directory recursively and loads Grok-style pattern files.
    Returns a dictionary: {pattern_name: pattern_body}.
    """
    patterns = {}
    path = Path(directory)
    if not path.exists():
        raise FileNotFoundError(f"Pattern directory not found: {path}")

    for file in path.glob("**/*"):
        if not file.is_file():
            continue
        logging.debug(f"Reading {file}")
        with open(file, encoding="utf-8") as f:
            for line_num, raw in enumerate(f, start=1):
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split(None, 1)
                if len(parts) != 2:
                    logging.warning(f"Ignoring malformed line {line_num} in {file.name}: {raw.rstrip()}")
                    continue
                name, body = parts
                if name in patterns:
                    logging.warning(f"Duplicate pattern '{name}' found (last in {file.name})")
                patterns[name] = body
    return patterns

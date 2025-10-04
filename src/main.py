#!/usr/bin/env python3

import logging
import sys
from grok import GrokTypeBuilder
from rule_loader import load_grok_patterns


def setup_logging(verbose: bool = True) -> None:
    """Configure console logging similar to [DEBUG]/[WARNING]/[ERROR] output."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format='[%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)]
    )


def main() -> None:
    setup_logging(verbose=False)
    logging.debug("Starting GrokTypeBuilder...")

    patterns = load_grok_patterns("./patterns/")
    builder = GrokTypeBuilder(patterns)
    type_registry = builder.build_registry()

    if type_registry is not None:
        for _ in sorted(type_registry.items()):
            print('.', end='')
        print()
    logging.info("Done.")


if __name__ == "__main__":
    main()

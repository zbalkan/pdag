#!/usr/bin/env python3

import logging
import sys
from grok import GrokTypeBuilder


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

    builder = GrokTypeBuilder("./patterns/")
    registry, complex_patterns = builder.build_registry()

    if registry is not None:
        for _, obj in sorted(registry.items()):
            print('.', end='')
        print()
    logging.info("Done.")


if __name__ == "__main__":
    main()

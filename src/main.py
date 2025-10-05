"""
Main demonstration for GrokLogNorm + MockLogStream.
"""

import logging
from grok_lognorm import GrokLogNorm
from mock_stream import MockLogStream


def main():
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    engine = GrokLogNorm("patterns/")
    if not engine.is_ready():
        logging.error("Failed to initialize normalization engine.")
        return

    stream = MockLogStream("samples/")
    for line in stream:
        result = engine.normalize(line)
        if result:
            print(f"[OK] {result}")
        else:
            print(f"[ERR] Unmatched: {line}")


if __name__ == "__main__":
    main()
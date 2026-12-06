"""Command-line demonstration for GrokLogNorm and MockLogStream."""
import argparse
import logging

from grok_lognorm import GrokLogNorm
from mock_stream import MockLogStream
from motif_registry import InvalidRulebaseError


def main(argv=None):
    parser = argparse.ArgumentParser(description="Normalize logs using explicit Grok entrypoints.")
    parser.add_argument("entrypoints", nargs="+", help="Eligible Grok rule names")
    parser.add_argument("--patterns", default="patterns/", help="Pattern directory")
    parser.add_argument("--samples", default="samples/", help="Log directory")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    try:
        engine = GrokLogNorm(args.patterns, entrypoints=args.entrypoints)
    except InvalidRulebaseError:
        return 1

    stream = MockLogStream(args.samples)
    for line in stream:
        result = engine.normalize(line)
        if result is not None:
            print(f"[OK] {result}")
        else:
            print(f"[ERR] Unmatched: {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

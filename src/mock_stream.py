"""
MockLogStream — a simple iterator that yields log lines
from one or more files in a directory, simulating a live feed.
"""

import os
import logging
from pathlib import Path
from typing import Iterator


class MockLogStream:
    """
    A mock log source that reads files line-by-line.

    It can simulate real-time ingestion by iterating over log lines
    in one or more files inside a directory. It filters out blank lines
    and comments (#...) by default.

    Example:
        stream = MockLogStream("logs/")
        for line in stream:
            print(line)
    """

    def __init__(self, log_dir: str, encoding: str = "utf-8", ignore_comments: bool = True):
        self.log_dir = Path(log_dir)
        self.encoding = encoding
        self.ignore_comments = ignore_comments
        self._files: list[Path] = []

        if not self.log_dir.exists():
            raise FileNotFoundError(f"Log directory not found: {self.log_dir}")

        self._collect_files()

    def _collect_files(self) -> None:
        """Enumerate readable log files in the given directory."""
        self._files = [
            f for f in sorted(self.log_dir.glob("**/*"))
            if f.is_file() and not f.name.startswith(".") and
            f.name.endswith(".log")
        ]
        logging.info(f"Loaded {len(self._files)} log file(s) from {self.log_dir}")

    def __iter__(self) -> Iterator[str]:
        """Iterator yielding log lines."""
        for file in self._files:
            logging.info(f"Streaming from {file.name}")
            try:
                with open(file, "r", encoding=self.encoding) as f:
                    for line_num, line in enumerate(f, start=1):
                        stripped = line.strip()
                        if not stripped:
                            continue
                        if self.ignore_comments and stripped.startswith("#"):
                            continue
                        yield stripped
            except Exception as e:
                logging.error(f"Error reading {file}: {e}")

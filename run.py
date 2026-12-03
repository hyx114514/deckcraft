#!/usr/bin/env python
"""Run req2deck from a checkout, with no install step.

    python run.py plan outline.md -o deck.json
    python run.py build deck.json -o out

The package lives in python/, which is not on sys.path by default, so this
shim is the zero-install entry point. `pip install .` gives you the same thing
as the `req2deck` command.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "python"))

from req2deck.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

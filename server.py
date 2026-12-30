#!/usr/bin/env python3
"""Starts Spark Auto. python3 server.py --help shows the options."""
import sys

if sys.version_info < (3, 9):
    sys.exit("Spark Auto needs Python 3.9 or newer. This is %d.%d." % sys.version_info[:2])

from spark_auto.server import main  # noqa: E402

main()

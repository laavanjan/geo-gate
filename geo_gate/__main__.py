"""Allow ``python -m geo_gate ...`` when the console script is not on PATH."""

import sys

from .cli import main

sys.exit(main())

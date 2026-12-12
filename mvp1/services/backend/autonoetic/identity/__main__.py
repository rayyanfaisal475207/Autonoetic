"""``python -m autonoetic.identity backfill <user_id> ...`` (see ``backfill``)."""

import sys

from autonoetic.identity.backfill import main

raise SystemExit(main(sys.argv[1:]))

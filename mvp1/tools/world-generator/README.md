# autonoetic-worldgen

Seeded synthetic world generator (F4). See [datasets/README.md](../../datasets/README.md).

DS3 layout-hard parsing files (tables, two-column pages, running headers and footers) with gold transcripts: `python -m autonoetic_worldgen.layout <world dirs> --out datasets/ds3/layout-hard` (`autonoetic_worldgen/layout.py`; results in [docs/evidence/ds3.md](../../docs/evidence/ds3.md)).

Human audit worksheets and their score: `python -m autonoetic_worldgen audit-sheets <world dir>` and `audit-score <world dir>` (`autonoetic_worldgen/audit.py`; see [datasets/README.md](../../datasets/README.md#human-audit)).

DS2 gold coverage check (model-free; flags stated facts without a gold span, refuses the locked test partition): `python -m autonoetic_worldgen coverage <world dir>` (`autonoetic_worldgen/coverage.py`; rule and review in [docs/evidence/ds2-coverage.md](../../docs/evidence/ds2-coverage.md)).

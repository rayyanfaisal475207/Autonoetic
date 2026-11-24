# contracts-ts

Generated artifacts from [`../contracts-py`](../contracts-py). **Do not edit by hand.**

- `schemas/*.schema.json`: JSON Schemas for the public contracts, plus `schemas/index.json` with the contracts version.
- TypeScript types are generated from these schemas when the web app is scaffolded (MVP1 0).

Regenerate from `mvp1/` after changing a Pydantic model, and commit the result:

```powershell
uv run --package autonoetic-contracts python -m autonoetic_contracts.schema_export --out packages/contracts-ts/schemas
```

CI job `contract-drift` fails if these files don't match the models.

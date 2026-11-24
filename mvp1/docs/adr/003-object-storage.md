# 003 — Object storage behind an interface; filesystem backend for MVP 1

| Field | Value |
|---|---|
| Status | Accepted for MVP 1; the deployment backend is **open for team decision** (adjustment A12) |
| Date | 2026-11-25 |
| Deciders | rayyanfaisal475207 |
| Workstream | Platform |
| Related | Implementation plan, *Technology Decisions* (Object storage: MinIO); mvp1/README.md §4 A12 |

## Context

The plan selects MinIO (S3 API) for uploads and exports. When MVP1 2 started (2026-11-25):

- a Docker Hub tag query for `minio/minio` returned no tags;
- the `minio` Python client's latest release was 2025-11-27;
- MinIO changed how it distributes its community edition during 2025.

Building on it now risks depending on an unmaintained image. Other S3-compatible servers are maintained, for example SeaweedFS (Apache-2.0), whose images were published the day before.

## Decision

1. All code uses an `ObjectStore` interface (`put`, `get`, `exists`, `delete`) in `autonoetic/ingestion/objects.py`.
2. **MVP 1 uses `FilesystemObjectStore`:**
   - atomic writes (temporary file, fsync, rename);
   - keys validated and confined to the storage root;
   - in Compose, a named Docker volume `objects` mounted at `/data/objects`.
3. **Keys are always tenant-namespaced:** `users/<user_id>/artifacts/<sha256>`. The database also enforces this with a CHECK constraint on `artifacts.object_key`.
4. **An S3-compatible backend is chosen before Pilot Readiness.** Candidates: SeaweedFS, Garage, or the deployment provider's managed S3. It only has to implement the same interface, and it uses the same keys.

## Alternatives considered

| Option | Why not chosen now |
|---|---|
| MinIO as planned | Image availability and client maintenance are uncertain (see Context) |
| SeaweedFS or Garage now | Adds a service (and image download, with little disk free on the dev machine) before any MVP 1 feature needs S3 semantics |
| Storing bytes in PostgreSQL | Bloats the canonical database and its backups; makes 50 MB uploads expensive |

## Consequences

- Deletion verification (E12) must check the object store through the same interface, so it works for either backend.
- Backups must include the `objects` volume until an S3 backend with its own replication is chosen.
- If the backend changes, the stored objects are migrated by copying keys. No schema change is needed.

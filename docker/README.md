# Local infrastructure (docker compose)

Services started by `docker compose up -d` from the repo root:

| Service | Port(s) | Purpose |
|---------|---------|---------|
| Postgres 16 + pgvector | 5432 | Canonical store and vector search |
| MinIO (Chainguard image) | 9000 (API), 9001 (console) | WORM raw archive |
| Memgraph | 7687 (Bolt), 7444 (HTTP) | Live graph projection |
| Memgraph test (`--profile test`) | 127.0.0.1:17687 (Bolt only) | Isolated graph for engine tests |

Credentials match `.env.example`. Data persists in named Docker volumes.

Default `docker compose up` starts only the live Memgraph on 7687 (volume
`memgraph_data`). Engine tests use `bolt://127.0.0.1:17687` on a separate
instance and volume (`memgraph_test_data`). The test service does not bind
host ports 7687 or 7444. Start it with:

```bash
docker compose --profile test up -d memgraph-test
```

## MinIO image note

The upstream `minio/minio` repository was removed from Docker Hub (Quay pulls
are unauthorized). Local compose uses Chainguard's rebuild
(`cgr.dev/chainguard/minio`), pinned by digest in `docker-compose.yml`, with
`user: "0:0"` so the named volume is writable. The engine still talks S3 via
the MinIO Python client; only the container source changed.

## Postgres init

`docker/postgres/init.sql` enables the `vector` extension on first boot.

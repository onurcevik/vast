# SQLite Operational Notes

VAST uses SQLite by default (`VAST_DATABASE_URL=sqlite:///./data/vast.db`). This is sufficient for single-machine deployments with modest concurrency. Below are key things to know.

## Concurrency and locking

SQLite uses file-level locking. Only one process can write at a time; readers do not block unless a write lock is held.

- **API + 1 worker** (the default Docker Compose setup) works well in practice. The API does short transactional writes (create job, update status); the worker does the same between pipeline stages.
- **Multiple workers** (`VAST_WORKER_CONCURRENCY > 1` or multiple worker containers sharing the same DB file) will encounter occasional `database is locked` errors under write contention. SQLAlchemy retries may mask this for light loads, but sustained parallelism will be unreliable.

## WAL mode

SQLAlchemy does not enable WAL (Write-Ahead Logging) by default. WAL mode improves read concurrency because readers and a single writer can operate simultaneously.

To enable it, run once against the database:

```sql
PRAGMA journal_mode=WAL;
```

Or add it as a connection event in your SQLAlchemy engine setup. WAL is persistent on the file — you only need to set it once per database.

## Backup

- **Simple:** copy the `.db` file (and any `-wal` / `-shm` files if WAL is enabled) while the application is stopped or idle.
- **Online:** use the SQLite `.backup` command via the `sqlite3` CLI while the app is running:

```bash
sqlite3 /app/data/vast.db ".backup /backups/vast-$(date +%s).db"
```

- Avoid copying the file while writes are actively in flight without WAL — you may get a corrupt snapshot.

## When to consider a server database

Move to PostgreSQL (or another server DB) when any of these apply:

- You need **multiple API replicas** behind a load balancer (each needs its own DB connection to a shared server, not a shared file).
- Write contention from **multiple workers** is causing `database is locked` errors.
- You need **point-in-time recovery**, **replication**, or **managed database hosting**.
- Your dataset grows large enough that SQLite's single-file model becomes inconvenient for operational tooling.

VAST's models and migrations use SQLAlchemy and Alembic, so switching `VAST_DATABASE_URL` to a PostgreSQL connection string is the main change. Run `alembic upgrade head` on the new database and verify.

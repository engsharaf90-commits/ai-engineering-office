# Database

PostgreSQL 16 with the pgvector extension. `init.sql` enables pgvector when the Docker volume is first created.
The schema is managed by Alembic: models in `backend/app/models/entities.py`, migrations in `backend/migrations/`.

```bash
cd backend
alembic upgrade head                                   # apply
alembic revision --autogenerate -m "describe change"   # after editing models
```

from alembic import context
from sqlalchemy import create_engine, pool

from docflow.infrastructure.db.settings import postgres_url

if context.is_offline_mode():
    context.configure(url=postgres_url(), literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(postgres_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()

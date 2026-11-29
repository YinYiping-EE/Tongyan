import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, pool_size=3, max_overflow=2,
                       connect_args={"connect_timeout": 3})

def db_session():
    with Session(engine) as db:
        yield db

def row(db, sql, **params):
    return db.execute(text(sql), params).mappings().first()

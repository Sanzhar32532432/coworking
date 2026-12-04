from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Replace 'postgres', 'your_password', and 'project_database' with your local details
DATABASE_URL="postgresql://postgres@localhost:5432/project"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
  db = SessionLocal()
  try:
    yield db
  finally:
    db.close()
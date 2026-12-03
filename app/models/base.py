from sqlalchemy.orm import declarative_base

MainBase = declarative_base()   # tables in the main database
LogsBase = declarative_base()   # tables in the logs database (no foreign keys to main)

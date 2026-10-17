from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker

# Para el prototipo usamos SQLite. 
# A futuro, para Oracle cambiará a algo como: "oracle+cx_oracle://usuario:password@host:puerto/servicio"
SQLALCHEMY_DATABASE_URL = "sqlite:///./bamocol_orm.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependencia para que cada endpoint abra y cierre la conexión automáticamente
def get_db():
    db = SessionLocal() 
    try:
        yield db
    finally:
        db.close()
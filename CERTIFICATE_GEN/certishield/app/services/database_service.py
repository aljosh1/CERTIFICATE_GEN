from datetime import datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

from app.config import Config


class DatabaseManager:
    """Creates engine/session and applies the explicit relational schema."""

    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self.engine = self._create_engine(self.config.SQLALCHEMY_DATABASE_URI)
        self.Session = scoped_session(sessionmaker(bind=self.engine, expire_on_commit=False))
        self._enable_sqlite_pragmas()
        self.initialize_schema()

    @staticmethod
    def _create_engine(uri: str):
        connect_args = {"check_same_thread": False} if uri.startswith("sqlite") else {}
        return create_engine(uri, connect_args=connect_args, future=True)

    def _enable_sqlite_pragmas(self):
        if not self.engine.dialect.name == "sqlite":
            return

        @event.listens_for(self.engine, "connect")
        def _set_sqlite(conn, _):
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    def initialize_schema(self):
        schema = """
        CREATE TABLE IF NOT EXISTS administrators (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS certificates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cert_id TEXT NOT NULL UNIQUE,
            student_name TEXT NOT NULL,
            matric_number TEXT NOT NULL,
            faculty TEXT NOT NULL,
            department TEXT NOT NULL,
            degree TEXT NOT NULL,
            grade TEXT NOT NULL,
            year TEXT NOT NULL,
            date_issued TEXT NOT NULL,
            signature TEXT NOT NULL,
            issued_by INTEGER,
            issuance_source TEXT NOT NULL DEFAULT 'individual',
            created_at TEXT NOT NULL,
            FOREIGN KEY (issued_by) REFERENCES administrators(id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_certificates_matric_year ON certificates(matric_number, year);
        CREATE INDEX IF NOT EXISTS ix_certificates_student_name ON certificates(student_name);
        CREATE INDEX IF NOT EXISTS ix_certificates_matric_number ON certificates(matric_number);
        CREATE INDEX IF NOT EXISTS ix_certificates_faculty ON certificates(faculty);
        CREATE INDEX IF NOT EXISTS ix_certificates_department ON certificates(department);
        CREATE INDEX IF NOT EXISTS ix_certificates_year ON certificates(year);
        CREATE INDEX IF NOT EXISTS ix_certificates_date_issued ON certificates(date_issued);
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            admin_id INTEGER,
            cert_id TEXT,
            details TEXT NOT NULL DEFAULT '',
            outcome TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (admin_id) REFERENCES administrators(id)
        );
        CREATE INDEX IF NOT EXISTS ix_audit_event_type ON audit_logs(event_type);
        CREATE INDEX IF NOT EXISTS ix_audit_cert_id ON audit_logs(cert_id);
        """
        self.config.SCHEMA_PATH.write_text(schema, encoding="utf-8")

        with self.engine.begin() as connection:
            for statement in schema.split(";"):
                if statement.strip():
                    connection.exec_driver_sql(statement)

    def drop_all(self):
        with self.engine.begin() as connection:
            for table in ("audit_logs", "certificates", "administrators"):
                connection.exec_driver_sql(f"DROP TABLE IF EXISTS {table}")

    @staticmethod
    def utcnow() -> str:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    username: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    department: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(50), default="일반 사원")
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    department: Mapped[str] = mapped_column(String(100), index=True)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ExpenseCategory(Base):
    __tablename__ = "expense_categories"

    account: Mapped[str] = mapped_column(String(100), primary_key=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    subs: Mapped[list] = mapped_column(JSONB)


class Receipt(Base):
    __tablename__ = "receipts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id"), index=True)
    doc: Mapped[str] = mapped_column(String(50))
    tax: Mapped[str] = mapped_column(String(20))
    merchant: Mapped[str] = mapped_column(String(200), default="")
    paid_on: Mapped[str] = mapped_column(String(20), default="")
    sub: Mapped[str] = mapped_column(String(100), default="")
    total: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    issues: Mapped[list] = mapped_column(JSONB)
    net_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    receipt_path: Mapped[str] = mapped_column(String(500))
    evidence_paths: Mapped[list] = mapped_column(JSONB)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class WebPerson(Base):
    __tablename__ = "web_people"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    department: Mapped[str] = mapped_column(String(100), index=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class WebReceipt(Base):
    __tablename__ = "web_receipts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    person_id: Mapped[str] = mapped_column(String(32), ForeignKey("web_people.id"), index=True)
    slip: Mapped[str] = mapped_column(String(64), index=True)
    img: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ai: Mapped[dict] = mapped_column(JSONB)
    employee: Mapped[dict] = mapped_column(JSONB)
    submitted: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    erp: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    erp_original: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    history: Mapped[list] = mapped_column(JSONB)
    requested: Mapped[bool] = mapped_column(Boolean, default=False)
    rotation: Mapped[int] = mapped_column(Integer, default=0)


class WebErpRow(Base):
    __tablename__ = "web_erp_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    person_id: Mapped[str] = mapped_column(String(32), index=True)
    values: Mapped[list] = mapped_column(JSONB)


class WebMeta(Base):
    __tablename__ = "web_meta"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    raw_headers: Mapped[list] = mapped_column(JSONB)
    source_scope: Mapped[str] = mapped_column(Text)
    batch_running: Mapped[bool] = mapped_column(Boolean, default=False)
    batch_checked_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    batch_number: Mapped[int] = mapped_column(Integer, default=0)

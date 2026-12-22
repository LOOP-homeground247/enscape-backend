from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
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
    version: Mapped[int] = mapped_column(Integer, default=1)
    settlement_month: Mapped[str | None] = mapped_column(String(7), nullable=True, index=True)
    slip_no: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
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
    version: Mapped[int] = mapped_column(Integer, default=1)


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


class VerifyJob(Base):
    __tablename__ = "verify_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    month: Mapped[str] = mapped_column(String(16), index=True)
    department: Mapped[str] = mapped_column(String(100), index=True)
    state: Mapped[str] = mapped_column(String(20), index=True, default="분석 중")
    fail_reason: Mapped[str] = mapped_column(Text, default="")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    progress_label: Mapped[str] = mapped_column(String(50), default="")
    current_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(32), default="")
    receipt_count: Mapped[int] = mapped_column(Integer, default=0)
    slip_count: Mapped[int] = mapped_column(Integer, default=0)
    transaction_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class VerifyRun(Base):
    __tablename__ = "verify_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_jobs.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    state: Mapped[str] = mapped_column(String(20), default="분석 중")
    fail_reason: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VerifyJobFile(Base):
    __tablename__ = "verify_job_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_jobs.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20), default="erp_xlsx")
    filename: Mapped[str] = mapped_column(String(300), default="")
    path: Mapped[str] = mapped_column(String(500), default="")
    state: Mapped[str] = mapped_column(String(20), default="대기")
    fail_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VerifyJobEvidence(Base):
    __tablename__ = "verify_job_evidence"
    __table_args__ = (UniqueConstraint("job_id", "receipt_id", name="uq_verify_job_receipt"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_jobs.id"), index=True)
    receipt_id: Mapped[str] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(16), default="mobile")
    receipt_version: Mapped[int] = mapped_column(Integer, default=1)
    department: Mapped[str] = mapped_column(String(100), default="")
    employee_id: Mapped[str] = mapped_column(String(32), default="")
    employee_name: Mapped[str] = mapped_column(String(100), default="")
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ocr_values: Mapped[dict] = mapped_column(JSONB)
    submitted_values: Mapped[dict] = mapped_column(JSONB)
    slip_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="KRW")


class VerifyErpRow(Base):
    __tablename__ = "verify_erp_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_jobs.id"), index=True)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_runs.id"), index=True)
    file_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    excel_row: Mapped[int] = mapped_column(Integer, default=0)
    slip_no: Mapped[str] = mapped_column(String(64), index=True, default="")
    row_key: Mapped[str] = mapped_column(String(64), index=True, default="")
    poster: Mapped[str] = mapped_column(String(100), default="")
    emp_no: Mapped[str] = mapped_column(String(32), default="")
    dept: Mapped[str] = mapped_column(String(100), default="")
    account: Mapped[str] = mapped_column(String(100), default="")
    p_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    debit: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    credit: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    desc_v: Mapped[str | None] = mapped_column(Text, nullable=True)
    shop: Mapped[str | None] = mapped_column(String(200), nullable=True)
    biz: Mapped[str | None] = mapped_column(String(40), nullable=True)
    paid_on: Mapped[str | None] = mapped_column(String(20), nullable=True)
    extra_ab: Mapped[str | None] = mapped_column(String(100), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    row_kind: Mapped[str] = mapped_column(String(16), default="other")
    raw_values: Mapped[list] = mapped_column(JSONB)


class VerifyTransaction(Base):
    __tablename__ = "verify_transactions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_jobs.id"), index=True)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_runs.id"), index=True)
    receipt_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    display_key: Mapped[str] = mapped_column(String(80), index=True)
    slip_no: Mapped[str] = mapped_column(String(64), default="", index=True)
    department: Mapped[str] = mapped_column(String(100), default="", index=True)
    employee_id: Mapped[str] = mapped_column(String(32), default="")
    employee_name: Mapped[str] = mapped_column(String(100), default="")
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    judgment: Mapped[str] = mapped_column(String(20), index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    unmatched: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    requested: Mapped[bool] = mapped_column(Boolean, default=False)
    receipt_values: Mapped[dict] = mapped_column(JSONB)
    erp_values: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ocr_values: Mapped[dict] = mapped_column(JSONB)
    submitted_values: Mapped[dict] = mapped_column(JSONB)
    erp_rows: Mapped[list] = mapped_column(JSONB)
    candidates: Mapped[list] = mapped_column(JSONB)
    extra_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    receipt_version: Mapped[int] = mapped_column(Integer, default=1)
    sort_key: Mapped[str] = mapped_column(String(80), index=True, default="")


class VerifyFieldResult(Base):
    __tablename__ = "verify_field_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[str] = mapped_column(String(64), ForeignKey("verify_transactions.id"), index=True)
    field: Mapped[str] = mapped_column(String(20))
    receipt_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    erp_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    diff: Mapped[str | None] = mapped_column(String(40), nullable=True)
    matched: Mapped[bool] = mapped_column(Boolean, default=False)
    recommended: Mapped[str | None] = mapped_column(Text, nullable=True)


class VerifyAction(Base):
    __tablename__ = "verify_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("verify_jobs.id"), index=True)
    transaction_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(50))
    note: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(100), default="")
    at: Mapped[str] = mapped_column(String(64), default="")
    before_values: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after_values: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    receipt_version: Mapped[int] = mapped_column(Integer, default=1)

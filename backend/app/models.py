from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Job(Base):
    __tablename__ = "jobs"

    job_id: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, primary_key=True)
    job_name: Mapped[str] = mapped_column(String, default="")
    owner: Mapped[str] = mapped_column(String, default="")
    queue: Mapped[str] = mapped_column(String, default="")
    state: Mapped[str] = mapped_column(String, index=True)
    priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_resources: Mapped[dict] = mapped_column(JSON, default=dict)
    allocated_resources: Mapped[dict] = mapped_column(JSON, default=dict)
    actual_resources: Mapped[dict] = mapped_column(JSON, default=dict)
    submit_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    waiting_duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    execution_host: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Node(Base):
    __tablename__ = "nodes"

    hostname: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, primary_key=True)
    state: Mapped[str] = mapped_column(String, index=True)
    total_cpus: Mapped[int | None] = mapped_column(Integer, nullable=True)
    available_cpus: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_gpus: Mapped[int | None] = mapped_column(Integer, nullable=True)
    available_gpus: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_capacity_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    available_memory_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    assigned_resources: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Queue(Base):
    __tablename__ = "queues"

    queue_name: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    started: Mapped[bool] = mapped_column(Boolean, default=True)
    job_count: Mapped[int] = mapped_column(Integer, default=0)
    running_jobs: Mapped[int] = mapped_column(Integer, default=0)
    queued_jobs: Mapped[int] = mapped_column(Integer, default=0)
    max_running: Mapped[int | None] = mapped_column(Integer, nullable=True)
    configured_resources: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Reservation(Base):
    __tablename__ = "reservations"

    reservation_id: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, primary_key=True)
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[str] = mapped_column(String, default="unknown")
    resource_allocation: Mapped[dict] = mapped_column(JSON, default=dict)


class ClusterSnapshot(Base):
    __tablename__ = "cluster_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String, index=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    cluster_id: Mapped[str] = mapped_column(String)
    job_count: Mapped[int] = mapped_column(Integer)
    node_count: Mapped[int] = mapped_column(Integer)
    cpu_utilization: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory_utilization: Mapped[float | None] = mapped_column(Float, nullable=True)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, index=True)
    category: Mapped[str] = mapped_column(String)
    severity: Mapped[str] = mapped_column(String, index=True)
    message: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class LogEntry(Base):
    __tablename__ = "log_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String, index=True)
    file_name: Mapped[str] = mapped_column(String)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    severity: Mapped[str] = mapped_column(String, index=True)
    event: Mapped[str] = mapped_column(Text)
    job_id: Mapped[str | None] = mapped_column(String, nullable=True)
    fingerprint: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)

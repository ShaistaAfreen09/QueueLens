import csv
import io
import shutil
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Base, SessionLocal, engine, get_db
from app.models import Alert, ClusterSnapshot, Job, LogEntry, Node, Queue, Reservation
from app.pbs.commands import COMMANDS, PBSCommandError
from app.services.analytics import overview, resource_analytics, wait_times
from app.services.collector import collect_live
from app.services.demo import advance_demo, seed_demo
from app.services.diagnostics import build_diagnostics
from app.services.logs import iter_log_file


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_demo(db)
    yield


app = FastAPI(title="QueueLens API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
app.state.live_verified = False
app.state.last_collection = None
app.state.last_error = None
REQUIRED_CLIENTS = {"qstat", "pbsnodes"}


def _source() -> str:
    return settings.mode


def _serialize(row) -> dict:
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


def _page(query, db: Session, page: int, page_size: int, filters=None) -> tuple[list, int]:
    if filters:
        query = query.where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return rows, total


def _paginated(rows: list, total: int, page: int, page_size: int, source: str) -> dict:
    return {
        "items": [_serialize(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "source": source,
    }


@app.get("/api/health")
def health():
    if settings.mode == "DEMO":
        connection = {"state": "demo", "message": "Synthetic demonstration records are active."}
    else:
        missing = sorted(command for command in REQUIRED_CLIENTS if shutil.which(command) is None)
        if app.state.live_verified:
            connection = {"state": "connected", "message": "PBS data collection succeeded.", "missing_clients": missing}
        elif missing:
            connection = {
                "state": "unavailable",
                "message": "PBS client commands are missing; install/configure the PBS client and select a reachable server.",
                "missing_clients": missing,
            }
        else:
            connection = {
                "state": "not_verified",
                "message": "PBS client commands are present, but a successful collection has not verified connectivity.",
                "missing_clients": [],
            }
        if app.state.last_error:
            connection["last_error"] = app.state.last_error
    return {
        "status": connection["state"],
        "mode": settings.mode,
        "source": _source(),
        "connection": connection,
        "last_collection": app.state.last_collection,
    }


@app.get("/api/cluster/status")
def cluster_status(db: Session = Depends(get_db)):
    snapshot = db.scalar(
        select(ClusterSnapshot).where(ClusterSnapshot.source == _source())
        .order_by(ClusterSnapshot.collected_at.desc()).limit(1)
    )
    return {
        "source": _source(),
        "cluster_id": snapshot.cluster_id if snapshot else settings.cluster_id,
        "collected_at": snapshot.collected_at if snapshot else None,
        "connection": health()["connection"],
        "overview": overview(db, _source()),
    }


@app.get("/api/jobs")
def jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = None,
    state: str | None = None,
    queue: str | None = None,
    db: Session = Depends(get_db),
):
    query = select(Job).where(Job.source == _source()).order_by(Job.submit_time.desc())
    filters = []
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(Job.job_id.ilike(term), Job.job_name.ilike(term), Job.owner.ilike(term)))
    if state:
        filters.append(Job.state == state.lower())
    if queue:
        filters.append(Job.queue == queue)
    rows, total = _page(query, db, page, page_size, filters)
    return _paginated(rows, total, page, page_size, _source())


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str, db: Session = Depends(get_db)):
    row = db.scalar(select(Job).where(Job.job_id == job_id, Job.source == _source()))
    if row is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' was not found in the active data source.")
    return _serialize(row)


@app.get("/api/nodes")
def nodes(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=200), state: str | None = None, db: Session = Depends(get_db)):
    query = select(Node).where(Node.source == _source()).order_by(Node.hostname)
    rows, total = _page(query, db, page, page_size, [Node.state.ilike(f"%{state}%")] if state else None)
    return _paginated(rows, total, page, page_size, _source())


@app.get("/api/queues")
def queues(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=200), db: Session = Depends(get_db)):
    rows, total = _page(
        select(Queue).where(Queue.source == _source()).order_by(Queue.queue_name),
        db, page, page_size,
    )
    return _paginated(rows, total, page, page_size, _source())


@app.get("/api/reservations")
def reservations(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=200), db: Session = Depends(get_db)):
    rows, total = _page(
        select(Reservation).where(Reservation.source == _source()).order_by(Reservation.start_time),
        db, page, page_size,
    )
    return _paginated(rows, total, page, page_size, _source())


@app.get("/api/analytics/overview")
def analytics_overview(db: Session = Depends(get_db)):
    return overview(db, _source())


@app.get("/api/analytics/wait-times")
def analytics_wait_times(db: Session = Depends(get_db)):
    return wait_times(db, _source())


@app.get("/api/analytics/resources")
def analytics_resources(db: Session = Depends(get_db)):
    return resource_analytics(db, _source())


@app.get("/api/diagnostics")
def diagnostics(db: Session = Depends(get_db)):
    items = build_diagnostics(db, _source())
    return {"source": _source(), "items": items, "total": len(items)}


@app.get("/api/alerts")
def alerts(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=200), db: Session = Depends(get_db)):
    rows, total = _page(
        select(Alert).where(Alert.source == _source()).order_by(Alert.timestamp.desc()),
        db, page, page_size,
    )
    return _paginated(rows, total, page, page_size, _source())


@app.get("/api/logs")
def logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    severity: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
):
    query = select(LogEntry).where(LogEntry.source == _source()).order_by(LogEntry.timestamp.desc().nullslast())
    filters = []
    if severity:
        filters.append(LogEntry.severity == severity.lower())
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(LogEntry.event.ilike(term), LogEntry.file_name.ilike(term)))
    rows, total = _page(query, db, page, page_size, filters)
    return _paginated(rows, total, page, page_size, _source())


@app.post("/api/collector/refresh")
def refresh(db: Session = Depends(get_db)):
    if settings.mode == "DEMO":
        result = advance_demo(db)
    else:
        try:
            result = collect_live(db)
        except (PBSCommandError, ValueError) as error:
            db.rollback()
            app.state.live_verified = False
            app.state.last_error = str(error)
            raise HTTPException(status_code=503, detail=str(error)) from error
        app.state.live_verified = True
        app.state.last_error = None
        warnings = result["warnings"]
        log_count = 0
        for path in settings.log_files:
            try:
                for entry in iter_log_file(path):
                    insert_result = db.execute(
                        sqlite_insert(LogEntry)
                        .values(**entry)
                        .on_conflict_do_nothing(index_elements=["fingerprint"])
                    )
                    log_count += insert_result.rowcount or 0
            except OSError as error:
                warnings.append(f"Could not read configured log copy '{path}': {error}")
        db.commit()
        result["logs_ingested"] = log_count
    app.state.last_collection = datetime.now(timezone.utc).isoformat()
    return {"message": "Collection completed.", "result": result, "source": _source()}


@app.get("/api/export/jobs")
def export_jobs(db: Session = Depends(get_db)):
    rows = db.scalars(select(Job).where(Job.source == _source()).order_by(Job.submit_time.desc())).all()
    output = io.StringIO()
    fields = [
        "job_id", "job_name", "owner", "queue", "state", "requested_resources",
        "allocated_resources", "submit_time", "start_time", "end_time",
        "execution_duration", "waiting_duration", "exit_status", "execution_host", "source",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        record = _serialize(row)
        record["requested_resources"] = str(record["requested_resources"])
        record["allocated_resources"] = str(record["allocated_resources"])
        record["source"] = _source()
        writer.writerow({field: record.get(field) for field in fields})
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=queuelens-jobs.csv"},
    )

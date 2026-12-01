"""Physical counts recorded by MMG shutdown staff, retained on the report volume."""
import datetime as dt
import json
import sqlite3
import uuid
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path

from upload_policy import MMG_SCHEDULE
import stocktake_completions

QUEENSLAND = dt.timezone(dt.timedelta(hours=10), "AEST")
COUNT_ROLES = {"manager", "store"}
FIELDS = ("round", "kind", "item_id", "quantity", "person")


class CountError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def shift_for(instant):
    local = instant.astimezone(QUEENSLAND)
    shift = "Day" if 6 <= local.hour < 18 else "Night"
    shift_day = local.date() - dt.timedelta(days=int(local.hour < 6))
    return local.isoformat(timespec="microseconds"), shift, shift_day.isoformat()


def published_report(report_path):
    html = Path(report_path).read_text(encoding="utf-8")
    start = html.index("const D=") + len("const D=")
    return json.JSONDecoder().raw_decode(html, start)[0]


def report_version(stat):
    return f"{stat.st_ino:x}-{stat.st_mtime_ns:x}-{stat.st_size:x}"


@lru_cache(maxsize=1)
def _review_inputs(path, revision):
    report = published_report(path)
    stocktake = report.get("stocktake")
    if not stocktake or stocktake.get("schedule") != MMG_SCHEDULE:
        raise CountError("A published MMG stocktake is needed for shift review.", 409)
    stamps = {"zero_available": report.get("sales_asat"), "failed_baseplan": report.get("asat"),
              "transactions": (report.get("shift_movements") or {}).get("as_at")}
    return stocktake, (report.get("costs") or {}).get("roster", []), stamps


def _published_review_inputs(data_dir):
    path = Path(data_dir) / "report.html"
    try:
        while True:
            revision = report_version(path.stat())
            stocktake, roster, stamps = _review_inputs(path, revision)
            if revision == report_version(path.stat()):
                return revision, stocktake, roster, stamps
    except CountError:
        raise
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise CountError("The published stocktake could not be read. Refresh to try again.", 503) from exc


def team_trends(data_dir, entries):
    from stocktake import team_count_trends

    try:
        _, stocktake, _, _ = _published_review_inputs(data_dir)
    except CountError:
        # The existing ledger can still be viewed while its report is unavailable.
        return None
    ledger_asat = dt.datetime.now(QUEENSLAND).isoformat(timespec="microseconds")
    return team_count_trends(stocktake, entries, ledger_asat)


def shift_review(data_dir):
    # The portal's rebuild module adds the report kit to the application path.
    from stocktake import shift_analysis

    revision, stocktake, roster, _ = _published_review_inputs(data_dir)
    ledger_asat = dt.datetime.now(QUEENSLAND).isoformat(timespec="microseconds")
    analysis = shift_analysis(stocktake, roster, all_entries(data_dir), ledger_asat,
                              approved_completions=approved_completions(data_dir))
    return {**analysis, "report_version": revision}


@lru_cache(maxsize=1)
def _inventory(report_path, revision):
    # Rebuilds publish this file by atomic replacement.
    stocktake = published_report(report_path)["stocktake"]
    if stocktake["schedule"] != MMG_SCHEDULE:
        raise CountError("The published report belongs to a different stocktake schedule.", 409)
    rows = stocktake["rows"]
    rounds = stocktake.get("rounds") or []
    opening_accepted = bool(rounds and rounds[0].get("carry_forward", {}).get("status") == "accepted")
    return {(row["kind"], row["key"]): row for row in rows}, opening_accepted


def current_item(data_dir, kind, item_id, stage=None):
    path = Path(data_dir) / "report.html"
    try:
        stat = path.stat()
        inventory, opening_accepted = _inventory(path, (stat.st_ino, stat.st_size, stat.st_mtime_ns))
    except CountError:
        raise
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        raise CountError("The current stock list is unavailable. Refresh the report and try again.", 503) from exc
    if stage == "opening" and opening_accepted:
        raise CountError("Opening inventory has been accepted. Record a during-shutdown or closeout count.", 409)
    row = inventory.get((kind, item_id))
    if row is None:
        raise CountError("This item is absent from the current MMG stock list. Refresh the report.", 409)
    return row


def connect(data_dir):
    conn = sqlite3.connect(Path(data_dir) / "stocktake.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS count_entries (
        schedule TEXT NOT NULL, request_id TEXT NOT NULL, round TEXT NOT NULL,
        kind TEXT NOT NULL, item_id TEXT NOT NULL, quantity INTEGER NOT NULL,
        person TEXT NOT NULL, counted_at TEXT NOT NULL, shift TEXT NOT NULL,
        shift_date TEXT NOT NULL, description TEXT NOT NULL, expected_quantity INTEGER,
        stock_status TEXT NOT NULL, PRIMARY KEY(schedule, request_id)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS closeout_approvals (
        schedule TEXT NOT NULL, reason TEXT NOT NULL, approved_on TEXT NOT NULL,
        approved_source_asat TEXT NOT NULL, approved_keys TEXT,
        last_source_asat TEXT NOT NULL, active_keys TEXT, PRIMARY KEY(schedule, reason)
    )""")
    return conn


@contextmanager
def _approval_ledger(root, preview):
    if not preview:
        with closing(connect(root)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
        return
    path = root / "stocktake.sqlite3"
    if not path.is_file():
        yield None
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        has_approvals = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='closeout_approvals'").fetchone()
        yield conn if has_approvals else None


def _completions(data_dir, job_dir, report_path=None):
    from publication_lock import published_files

    root = Path(data_dir)
    path = Path(report_path) if report_path is not None else root / "report.html"
    with published_files(root):
        try:
            stocktake, _, stamps = _review_inputs(path, report_version(path.stat()))
        except (CountError, OSError, ValueError, TypeError, AttributeError):
            return [], {}, {}
        if len(stocktake.get("rounds") or []) < 2 or not stocktake.get("rows"):
            return [], {}, stocktake
        job = Path(job_dir or root / "job")
        sources = stocktake_completions.eligible_sources(stocktake["rows"], stamps, job)
        returns = stocktake_completions.returned_tools(stocktake, stamps.get('transactions'), job, path)
        if returns is not None:
            sources['returned_on_30_nov'] = returns
        if not sources:
            return [], {}, stocktake
        preview = report_path is not None
        with _approval_ledger(root, preview) as conn:
            rows, captured = stocktake_completions.reconcile(conn, sources, preview)
    return rows, captured, stocktake


def approved_completions(data_dir, *, job_dir=None, report_path=None):
    """Preview a staged report, or apply the release approval to the published closeout."""
    return _completions(data_dir, job_dir, report_path)[0]


def completion_summary(data_dir, *, job_dir=None):
    rows, captured, stocktake = _completions(data_dir, job_dir)
    return stocktake_completions.summary(rows, captured, stocktake, all_entries(data_dir)) if captured else {}


def all_entries(data_dir):
    with closing(connect(data_dir)) as conn:
        records = conn.execute("SELECT * FROM count_entries WHERE schedule=? ORDER BY rowid", (MMG_SCHEDULE,))
        return [dict(row) for row in records]


def record(data_dir, payload, roster):
    if not isinstance(payload, dict):
        raise CountError("Choose an item, your name, the count round and a quantity.")
    try:
        request_id = str(uuid.UUID(payload["request_id"]))
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise CountError("Start this count again to get a new entry ID.") from exc
    kind, quantity = payload.get("kind"), payload.get("quantity")
    if payload.get("round") not in ("opening", "routine", "closeout") or kind not in ("tool", "cons"):
        raise CountError("Select a stocktake round and a stock item.")
    if not isinstance(payload.get("item_id"), str) or not payload["item_id"]:
        raise CountError("Choose an item from the current stock list.")
    if payload.get("person") not in roster:
        raise CountError("Choose your first and last name from the roster.")
    limit = 1 if kind == "tool" else 2147483647
    if type(quantity) is not int or not 0 <= quantity <= limit:
        raise CountError("Record 0 or 1 for this tool." if kind == "tool" else "Enter a whole, non-negative quantity.")
    with closing(connect(data_dir)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        key = (MMG_SCHEDULE, request_id)
        prior = conn.execute("SELECT * FROM count_entries WHERE schedule=? AND request_id=?", key).fetchone()
        if prior:
            if any(prior[field] != payload[field] for field in FIELDS):
                raise CountError("This entry ID has already been used for a different count.", 409)
            return dict(prior)
        row = current_item(data_dir, kind, payload["item_id"], payload["round"])
        counted_at, shift, shift_date = shift_for(dt.datetime.now(dt.timezone.utc))
        entry = {field: payload[field] for field in FIELDS}
        entry.update(schedule=MMG_SCHEDULE, request_id=request_id, counted_at=counted_at, shift=shift,
                     shift_date=shift_date, description=row["name"], expected_quantity=row["expected"],
                     stock_status=row.get("status", ""))
        conn.execute("""INSERT INTO count_entries (
            schedule, request_id, round, kind, item_id, quantity, person, counted_at, shift,
            shift_date, description, expected_quantity, stock_status
        ) VALUES (
            :schedule, :request_id, :round, :kind, :item_id, :quantity, :person, :counted_at, :shift,
            :shift_date, :description, :expected_quantity, :stock_status
        )""", entry)
        return entry

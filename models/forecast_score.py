import asyncio
from psycopg2.extras import RealDictCursor
from services.db_conn import _db


async def _ensure_schema():
    def _run():
        with _db() as conn, conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS forecast_scores (
                    base_time         TIMESTAMPTZ NOT NULL,
                    method            TEXT NOT NULL,
                    threshold_mm      REAL NOT NULL,
                    hits              INTEGER NOT NULL,
                    misses            INTEGER NOT NULL,
                    false_alarms      INTEGER NOT NULL,
                    correct_negatives INTEGER NOT NULL,
                    PRIMARY KEY (base_time, method, threshold_mm)
                )
            """)
    await asyncio.to_thread(_run)


async def save_scores(rows: list[tuple]) -> None:
    def _insert():
        with _db() as conn, conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO forecast_scores (base_time, method, threshold_mm,"
                " hits, misses, false_alarms, correct_negatives)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                rows,
            )
    await asyncio.to_thread(_insert)


async def get_summary(days: int) -> list:
    def _fetch():
        with _db() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT threshold_mm, method, COUNT(*) AS checks, SUM(hits) AS hits,"
                " SUM(misses) AS misses, SUM(false_alarms) AS false_alarms"
                " FROM forecast_scores WHERE base_time > NOW() - %s * INTERVAL '1 day'"
                " GROUP BY threshold_mm, method ORDER BY threshold_mm, method",
                (days,),
            )
            return [dict(r) for r in cur.fetchall()]
    return await asyncio.to_thread(_fetch)

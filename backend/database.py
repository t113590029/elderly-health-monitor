import sqlite3
from pathlib import Path
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "health_monitor.db"


def get_db():
    """建立 SQLite 資料庫連線。"""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """初始化資料庫及資料表。"""
    conn = get_db()

    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS devices (
                device_id TEXT PRIMARY KEY,
                last_seen TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vitals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                heart_rate INTEGER NOT NULL,
                fall INTEGER NOT NULL CHECK (fall IN (0, 1)),
                motion INTEGER NOT NULL CHECK (motion IN (0, 1)),
                received_at TEXT NOT NULL,
                FOREIGN KEY (device_id)
                    REFERENCES devices(device_id)
            );

            CREATE INDEX IF NOT EXISTS idx_vitals_device_time
            ON vitals(device_id, received_at);
        """)

        conn.commit()
        print("[Database] Initialized successfully.")

    finally:
        conn.close()


def get_server_time():
    """取得伺服器目前的 UTC 時間。"""
    return datetime.now(timezone.utc).isoformat()


def update_device(conn, device_id, received_at):
    """登記裝置或更新最後收到訊息的時間。"""
    conn.execute("""
        INSERT INTO devices (device_id, last_seen)
        VALUES (?, ?)
        ON CONFLICT(device_id)
        DO UPDATE SET last_seen = excluded.last_seen
    """, (device_id, received_at))


def save_vitals(device_id, data, received_at):
    """儲存健康資料並更新 last_seen。"""
    conn = get_db()

    try:
        with conn:
            update_device(conn, device_id, received_at)

            conn.execute("""
                INSERT INTO vitals (
                    device_id,
                    timestamp,
                    heart_rate,
                    fall,
                    motion,
                    received_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                device_id,
                data["timestamp"],
                data["heart_rate"],
                int(data["fall"]),
                int(data["motion"]),
                received_at
            ))

        print(f"[Database] Vitals saved: {device_id}")

    finally:
        conn.close()


def save_heartbeat(device_id, received_at):
    """收到 heartbeat 時更新 last_seen。"""
    conn = get_db()

    try:
        with conn:
            update_device(conn, device_id, received_at)

        print(f"[Database] Heartbeat saved: {device_id}")

    finally:
        conn.close()


def get_devices():
    """取得所有裝置資料。"""
    conn = get_db()

    try:
        rows = conn.execute("""
            SELECT device_id, last_seen
            FROM devices
            ORDER BY device_id
        """).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


def get_vitals(device_id):
    """取得指定裝置最近 100 筆健康紀錄。"""
    conn = get_db()

    try:
        rows = conn.execute("""
            SELECT *
            FROM vitals
            WHERE device_id = ?
            ORDER BY received_at DESC, id DESC
            LIMIT 100
        """, (device_id,)).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


if __name__ == "__main__":
    init_db()

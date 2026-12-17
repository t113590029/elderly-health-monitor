import sqlite3
import re
import hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta
import secrets
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "health_monitor.db"
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
SESSION_DURATION_MINUTES = 30
TELEGRAM_BIND_DURATION_MINUTES = 5
# ==================================================
# RBAC Role Definitions
# ==================================================

ROLE_FAMILY = "family"
ROLE_DOCTOR = "doctor"
ROLE_CAREGIVER = "caregiver"

VALID_ROLES = frozenset({
    ROLE_FAMILY,
    ROLE_DOCTOR,
    ROLE_CAREGIVER
})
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
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            -- ==================== Sessions Table ====================

            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_user_id
            ON sessions(user_id);
            
                        -- ==================== Device Permissions Table ====================

            CREATE TABLE IF NOT EXISTS device_permissions (
                user_id INTEGER NOT NULL,
                device_id TEXT NOT NULL,
                granted_at TEXT NOT NULL,

                PRIMARY KEY (user_id, device_id),

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE,

                FOREIGN KEY (device_id)
                    REFERENCES devices(device_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_permissions_device_id
            ON device_permissions(device_id);
            
                        -- ==================== Access Logs Table ====================

            CREATE TABLE IF NOT EXISTS access_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                occurred_at TEXT NOT NULL,
                actor_type TEXT NOT NULL
                    CHECK (actor_type IN ('anonymous', 'user', 'service')),
                user_id INTEGER,
                role TEXT,
                method TEXT NOT NULL,
                endpoint TEXT NOT NULL,
                device_id TEXT,
                target_user_id INTEGER,
                status_code INTEGER NOT NULL,
                source_ip TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_access_logs_time
            ON access_logs(occurred_at);

            CREATE INDEX IF NOT EXISTS idx_access_logs_user
            ON access_logs(user_id);
                        -- ==================== Telegram Binding Codes ====================

            CREATE TABLE IF NOT EXISTS telegram_bind_codes (
                user_id INTEGER PRIMARY KEY,
                code_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            );
        """)
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(users)")
        }

        if "telegram_chat_id" not in columns:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN telegram_chat_id TEXT
            """)
        
        if "telegram_verified_at" not in columns:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN telegram_verified_at TEXT
            """)

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_verified_telegram_chat
            ON users(telegram_chat_id)
            WHERE telegram_verified_at IS NOT NULL
              AND telegram_chat_id IS NOT NULL
        """)
            
        if "failed_attempts" not in columns:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0
                CHECK (failed_attempts >= 0)
            """)

        if "locked_until" not in columns:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN locked_until TEXT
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

def create_user(username, password_hash, role):
    """建立使用者帳號。"""

    if not isinstance(role, str) or role not in VALID_ROLES:
        raise ValueError("Invalid user role.")

    conn = get_db()

    try:
        with conn:
            cursor = conn.execute("""
                INSERT INTO users (
                    username,
                    password_hash,
                    role,
                    created_at
                )
                VALUES (?, ?, ?, ?)
            """, (
                username,
                password_hash,
                role,
                get_server_time()
            ))

            return cursor.lastrowid

    finally:
        conn.close()


def get_user_by_username(username):
    """根據帳號查詢使用者。"""
    conn = get_db()

    try:
        row = conn.execute("""
            SELECT id, username, password_hash, role,
                failed_attempts, locked_until
            FROM users
            WHERE username = ?
        """, (username,)).fetchone()

        return dict(row) if row else None

    finally:
        conn.close()

# -------------------- Authorized Alert Recipients --------------------

def get_alert_recipients(device_id):
    """取得指定裝置有權接收警報的使用者。"""

    conn = get_db()

    try:
        rows = conn.execute("""
            SELECT
                users.id,
                users.username,
                users.role,
                users.telegram_chat_id
            FROM users
            JOIN device_permissions
                ON users.id = device_permissions.user_id
            WHERE device_permissions.device_id = ?
            AND users.role IN (?, ?)
            AND users.telegram_chat_id IS NOT NULL
            AND TRIM(users.telegram_chat_id) != ''
            AND users.telegram_verified_at IS NOT NULL
            ORDER BY users.id
        """, (
            device_id,
            ROLE_FAMILY,
            ROLE_CAREGIVER
        )).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()

# -------------------- Reset Telegram Binding --------------------

def set_telegram_chat_id(user_id, chat_id):
    """設定或解除 Chat ID，並清除既有驗證狀態。"""

    conn = get_db()

    try:
        with conn:
            cursor = conn.execute("""
                UPDATE users
                SET telegram_chat_id = ?,
                    telegram_verified_at = NULL
                WHERE id = ?
            """, (chat_id, user_id))

            if cursor.rowcount != 1:
                return False

            conn.execute("""
                DELETE FROM telegram_bind_codes
                WHERE user_id = ?
            """, (user_id,))

            return True

    finally:
        conn.close()

def record_failed_login(user_id):
    """記錄登入失敗，達到上限時鎖定帳號。"""
    conn = get_db()

    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            user = conn.execute("""
                SELECT failed_attempts, locked_until
                FROM users
                WHERE id = ?
            """, (user_id,)).fetchone()

            if user is None:
                return None

            now = datetime.now(timezone.utc)
            attempts = user["failed_attempts"]

            if user["locked_until"]:
                locked_until = datetime.fromisoformat(
                    user["locked_until"]
                )

                if locked_until > now:
                    return user["locked_until"]

                attempts = 0

            attempts += 1
            locked_until = None

            if attempts >= MAX_LOGIN_ATTEMPTS:
                locked_until = (
                    now + timedelta(minutes=LOCKOUT_MINUTES)
                ).isoformat()

            conn.execute("""
                UPDATE users
                SET failed_attempts = ?, locked_until = ?
                WHERE id = ?
            """, (attempts, locked_until, user_id))

            return locked_until

    finally:
        conn.close()
        
def reset_failed_login(user_id):
    """確認帳號未被鎖定，並重置登入失敗紀錄。"""
    conn = get_db()

    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            now = get_server_time()

            cursor = conn.execute("""
                UPDATE users
                SET failed_attempts = 0,
                    locked_until = NULL
                WHERE id = ?
                  AND (
                      locked_until IS NULL
                      OR locked_until <= ?
                  )
            """, (user_id, now))

            return cursor.rowcount == 1

    finally:
        conn.close()
        
# ==================================================
# Session Management
# ==================================================

def create_session(user_id):
    """建立具有有效期限的 Session。"""
    session_id = secrets.token_urlsafe(32)

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(
        minutes=SESSION_DURATION_MINUTES
    )

    conn = get_db()

    try:
        with conn:
            conn.execute("""
                INSERT INTO sessions (
                    session_id,
                    user_id,
                    created_at,
                    expires_at
                )
                VALUES (?, ?, ?, ?)
            """, (
                session_id,
                user_id,
                now.isoformat(),
                expires_at.isoformat()
            ))

        return session_id

    finally:
        conn.close()

# -------------------- Session Validation --------------------

def validate_session(session_id, user_id):
    """驗證 Session 是否存在、屬於該使用者且尚未過期。"""
    conn = get_db()

    try:
        row = conn.execute("""
            SELECT session_id
            FROM sessions
            WHERE session_id = ?
              AND user_id = ?
              AND expires_at > ?
        """, (
            session_id,
            user_id,
            get_server_time()
        )).fetchone()

        return row is not None

    finally:
        conn.close()

# -------------------- Session Revocation --------------------

def revoke_session(session_id):
    """撤銷指定的 Session，使舊 Cookie 失效。"""
    conn = get_db()

    try:
        with conn:
            cursor = conn.execute("""
                DELETE FROM sessions
                WHERE session_id = ?
            """, (session_id,))

            return cursor.rowcount == 1

    finally:
        conn.close()

# ==================================================
# Device Permission Management
# ==================================================

def assign_family_device(user_id, device_id):
    """由管理流程建立家屬與裝置的初始關聯。"""

    conn = get_db()

    try:
        with conn:
            cursor = conn.execute("""
                INSERT INTO device_permissions (
                    user_id,
                    device_id,
                    granted_at
                )
                SELECT id, ?, ?
                FROM users
                WHERE id = ?
                  AND role = ?
                  AND EXISTS (
                      SELECT 1
                      FROM devices
                      WHERE device_id = ?
                  )
                ON CONFLICT(user_id, device_id) DO NOTHING
            """, (
                device_id,
                get_server_time(),
                user_id,
                ROLE_FAMILY,
                device_id
            ))

            return cursor.rowcount == 1

    finally:
        conn.close()

# -------------------- Grant Device Permission --------------------

def grant_device_permission(family_id, target_user_id, device_id):
    """授權醫師或照護人員存取指定裝置。"""

    conn = get_db()

    try:
        with conn:
            cursor = conn.execute("""
                INSERT INTO device_permissions (
                    user_id,
                    device_id,
                    granted_at
                )
                SELECT target.id, ?, ?
                FROM users AS target
                WHERE target.id = ?
                  AND target.role IN (?, ?)
                  AND EXISTS (
                      SELECT 1
                      FROM device_permissions AS permission
                      JOIN users AS owner
                          ON owner.id = permission.user_id
                      WHERE owner.id = ?
                        AND owner.role = ?
                        AND permission.device_id = ?
                  )
                ON CONFLICT(user_id, device_id) DO NOTHING
            """, (
                device_id,
                get_server_time(),
                target_user_id,
                ROLE_DOCTOR,
                ROLE_CAREGIVER,
                family_id,
                ROLE_FAMILY,
                device_id
            ))

            return cursor.rowcount == 1

    finally:
        conn.close()
        
# -------------------- Revoke Device Permission --------------------

def revoke_device_permission(family_id, target_user_id, device_id):
    """撤銷醫師或照護人員的指定裝置權限。"""

    conn = get_db()

    try:
        with conn:
            cursor = conn.execute("""
                DELETE FROM device_permissions
                WHERE user_id = ?
                  AND device_id = ?
                  AND EXISTS (
                      SELECT 1
                      FROM users
                      WHERE id = ?
                        AND role IN (?, ?)
                  )
                  AND EXISTS (
                      SELECT 1
                      FROM device_permissions AS permission
                      JOIN users AS owner
                          ON owner.id = permission.user_id
                      WHERE owner.id = ?
                        AND owner.role = ?
                        AND permission.device_id = ?
                  )
            """, (
                target_user_id,
                device_id,
                target_user_id,
                ROLE_DOCTOR,
                ROLE_CAREGIVER,
                family_id,
                ROLE_FAMILY,
                device_id
            ))

            return cursor.rowcount == 1

    finally:
        conn.close()
        
# -------------------- Authorized Device Query --------------------

def get_authorized_devices(user_id):
    """取得使用者有權查看的裝置清單。"""

    conn = get_db()

    try:
        rows = conn.execute("""
            SELECT devices.device_id, devices.last_seen
            FROM devices
            JOIN device_permissions
                ON devices.device_id = device_permissions.device_id
            JOIN users
                ON users.id = device_permissions.user_id
            WHERE users.id = ?
              AND users.role IN (?, ?)
            ORDER BY devices.device_id
        """, (
            user_id,
            ROLE_FAMILY,
            ROLE_DOCTOR
        )).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()
        
# -------------------- Authorized Vitals Query --------------------

def get_authorized_vitals(user_id, device_id):
    """取得使用者有權查看的最近 100 筆健康資料。"""

    conn = get_db()

    try:
        rows = conn.execute("""
            SELECT vitals.*
            FROM device_permissions AS permission
            JOIN users
                ON users.id = permission.user_id
            LEFT JOIN vitals
                ON vitals.device_id = permission.device_id
            WHERE permission.user_id = ?
              AND permission.device_id = ?
              AND users.role IN (?, ?)
            ORDER BY vitals.received_at DESC, vitals.id DESC
            LIMIT 100
        """, (
            user_id,
            device_id,
            ROLE_FAMILY,
            ROLE_DOCTOR
        )).fetchall()

        if not rows:
            return None

        if rows[0]["id"] is None:
            return []

        return [dict(row) for row in rows]

    finally:
        conn.close()
        
# -------------------- Permission List Query --------------------

def get_device_permissions(family_id, device_id):
    """取得家屬所管理裝置的授權名單。"""

    conn = get_db()

    try:
        rows = conn.execute("""
            SELECT granted.*
            FROM device_permissions AS ownership
            JOIN users AS owner
                ON owner.id = ownership.user_id
            LEFT JOIN (
                SELECT
                    permission.device_id,
                    target.id AS user_id,
                    target.username,
                    target.role,
                    permission.granted_at
                FROM device_permissions AS permission
                JOIN users AS target
                    ON target.id = permission.user_id
                WHERE target.role IN (?, ?)
            ) AS granted
                ON granted.device_id = ownership.device_id
            WHERE ownership.user_id = ?
              AND ownership.device_id = ?
              AND owner.role = ?
            ORDER BY granted.user_id
        """, (
            ROLE_DOCTOR,
            ROLE_CAREGIVER,
            family_id,
            device_id,
            ROLE_FAMILY
        )).fetchall()

        if not rows:
            return None

        if rows[0]["user_id"] is None:
            return []

        return [dict(row) for row in rows]

    finally:
        conn.close()
        
# ==================================================
# Access Logging
# ==================================================

def write_access_log(
    actor_type,
    user_id,
    role,
    method,
    endpoint,
    device_id,
    target_user_id,
    status_code,
    source_ip
):
    """記錄一次 API 存取行為。"""

    conn = get_db()

    try:
        with conn:
            conn.execute("""
                INSERT INTO access_logs (
                    occurred_at,
                    actor_type,
                    user_id,
                    role,
                    method,
                    endpoint,
                    device_id,
                    target_user_id,
                    status_code,
                    source_ip
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                get_server_time(),
                actor_type,
                user_id,
                role,
                method,
                endpoint,
                device_id,
                target_user_id,
                status_code,
                source_ip
            ))

    finally:
        conn.close()
        
# ==================================================
# Telegram Binding Verification
# ==================================================

def create_telegram_bind_code(user_id):
    """產生有效期限為 5 分鐘的一次性綁定碼。"""

    code = secrets.token_urlsafe(24)
    code_hash = hashlib.sha256(
        code.encode("utf-8")
    ).hexdigest()

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(
        minutes=TELEGRAM_BIND_DURATION_MINUTES
    )

    conn = get_db()

    try:
        with conn:
            cursor = conn.execute("""
                INSERT INTO telegram_bind_codes (
                    user_id,
                    code_hash,
                    created_at,
                    expires_at
                )
                SELECT id, ?, ?, ?
                FROM users
                WHERE id = ?
                  AND role IN (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    code_hash = excluded.code_hash,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at
            """, (
                code_hash,
                now.isoformat(),
                expires_at.isoformat(),
                user_id,
                ROLE_FAMILY,
                ROLE_CAREGIVER
            ))

            if cursor.rowcount != 1:
                return None

        return code

    finally:
        conn.close()
        
# -------------------- Confirm Telegram Binding --------------------

def confirm_telegram_binding(code, chat_id):
    """驗證一次性綁定碼並建立 Telegram 綁定。"""

    if not isinstance(code, str):
        return False

    if not re.fullmatch(r"[A-Za-z0-9_-]{32}", code):
        return False

    if not isinstance(chat_id, str):
        return False

    if not re.fullmatch(r"[1-9][0-9]{0,18}", chat_id):
        return False

    if int(chat_id) > 2**63 - 1:
        return False

    code_hash = hashlib.sha256(
        code.encode("utf-8")
    ).hexdigest()

    conn = get_db()

    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            now = get_server_time()

            binding = conn.execute("""
                SELECT telegram_bind_codes.user_id
                FROM telegram_bind_codes
                JOIN users
                    ON users.id = telegram_bind_codes.user_id
                WHERE code_hash = ?
                  AND expires_at > ?
                  AND users.role IN (?, ?)
            """, (
                code_hash,
                now,
                ROLE_FAMILY,
                ROLE_CAREGIVER
            )).fetchone()

            if binding is None:
                return False

            user_id = binding["user_id"]

            cursor = conn.execute("""
                UPDATE users
                SET telegram_chat_id = ?,
                    telegram_verified_at = ?
                WHERE id = ?
                  AND NOT EXISTS (
                      SELECT 1
                      FROM users AS other
                      WHERE other.telegram_chat_id = ?
                        AND other.telegram_verified_at IS NOT NULL
                        AND other.id != ?
                  )
            """, (
                chat_id,
                now,
                user_id,
                chat_id,
                user_id
            ))

            if cursor.rowcount != 1:
                return False

            conn.execute("""
                DELETE FROM telegram_bind_codes
                WHERE user_id = ?
            """, (user_id,))

            return True

    finally:
        conn.close()
# ==================== Main ====================

if __name__ == "__main__":
    init_db()

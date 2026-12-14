PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('officer', 'collector', 'enro')),
    password_hash TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    area TEXT NOT NULL DEFAULT '',      -- collectors: the barangays they cover, comma-separated
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS barangays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    municipality TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS puroks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    barangay_id INTEGER NOT NULL REFERENCES barangays(id),
    name TEXT NOT NULL,
    UNIQUE (barangay_id, name)
);

CREATE TABLE IF NOT EXISTS routes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    purok_id INTEGER NOT NULL REFERENCES puroks(id),
    stops TEXT NOT NULL DEFAULT '',
    collection_day TEXT NOT NULL CHECK (collection_day IN
        ('Mon','Tue','Wed','Thu','Fri','Sat','Sun')),
    collector_id INTEGER REFERENCES users(id),
    collection_time TEXT NOT NULL DEFAULT '06:00',
    path TEXT NOT NULL DEFAULT ''          -- route line drawn by an officer: JSON list of [lat, lng]
);

CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collected_on TEXT NOT NULL,
    purok_id INTEGER NOT NULL REFERENCES puroks(id),
    waste_type TEXT NOT NULL CHECK (waste_type IN
        ('biodegradable','recyclable','residual','special')),
    weight_kg REAL NOT NULL CHECK (weight_kg > 0),
    collector_id INTEGER REFERENCES users(id),
    route_id INTEGER REFERENCES routes(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS violations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_on TEXT NOT NULL,
    purok_id INTEGER NOT NULL REFERENCES puroks(id),
    violation_type TEXT NOT NULL,
    description TEXT,
    recorded_by INTEGER REFERENCES users(id),
    resolved INTEGER NOT NULL DEFAULT 0 CHECK (resolved IN (0, 1))
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    source TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    records_in INTEGER NOT NULL,
    records_out INTEGER NOT NULL,
    rejected INTEGER NOT NULL DEFAULT 0,
    seconds REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_rejects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    row_no INTEGER,
    reason TEXT NOT NULL
);

-- A collector taps "Mark as done" when he finishes a route; one row per route per day.
CREATE TABLE IF NOT EXISTS route_done (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    route_id INTEGER NOT NULL REFERENCES routes(id),
    done_on TEXT NOT NULL,
    done_at TEXT NOT NULL,
    done_by INTEGER REFERENCES users(id),
    UNIQUE (route_id, done_on)
);

-- Messages inside EcoTrack (the chat icon next to the name). One row per person who gets it, so a
-- message to all collectors shows up in each collector's own chat with the officer. read_at stays
-- empty until the person opens that chat. kind: 'chat' (typed), 'reminder' (today's routes),
-- 'late' (route not done; route_id says which, so each late route is messaged once a day).
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL REFERENCES users(id),
    recipient_id INTEGER NOT NULL REFERENCES users(id),
    body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
    kind TEXT NOT NULL DEFAULT 'chat' CHECK (kind IN ('chat', 'reminder', 'late')),
    route_id INTEGER,
    sent_at TEXT NOT NULL,
    read_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_inbox ON messages (recipient_id, read_at);

CREATE TABLE IF NOT EXISTS users (
  email TEXT PRIMARY KEY,
  name TEXT, org TEXT,
  pw_hash TEXT, pw_salt TEXT, pw_iter INTEGER DEFAULT 100000,
  groups TEXT DEFAULT '',
  active INTEGER DEFAULT 1,
  session_ver INTEGER DEFAULT 1,
  created_at INTEGER, last_login INTEGER
);
CREATE TABLE IF NOT EXISTS login_attempts (
  key TEXT PRIMARY KEY, fails INTEGER, first_at INTEGER, locked_until INTEGER
);
CREATE TABLE IF NOT EXISTS case_access (
  slug TEXT PRIMARY KEY, groups TEXT DEFAULT '', users TEXT DEFAULT '', updated_at INTEGER
);
CREATE TABLE IF NOT EXISTS admin_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, admin TEXT, action TEXT, target TEXT, detail TEXT
);

-- Success Scholar SQLite database
-- The backend creates the database file automatically at SQLITE_DB_PATH.
-- The schema is applied automatically when the FastAPI app starts.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS courses (
  course_id TEXT PRIMARY KEY,
  course_name TEXT NOT NULL,
  duration_months INTEGER NOT NULL DEFAULT 12 CHECK (duration_months > 0),
  total_weeks INTEGER NOT NULL DEFAULT 52 CHECK (total_weeks > 0),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO courses (course_id, course_name, duration_months, total_weeks, is_active) VALUES
  ('communication', 'Communication & Career Readiness', 12, 52, 1),
  ('digital', 'Digital Skills & AI Productivity', 12, 52, 1),
  ('personality', 'Personality Development & Interview Readiness', 12, 52, 1)
ON CONFLICT(course_id) DO UPDATE SET
  course_name = excluded.course_name,
  duration_months = excluded.duration_months,
  total_weeks = excluded.total_weeks,
  is_active = excluded.is_active;

CREATE TABLE IF NOT EXISTS users (
  user_id INTEGER PRIMARY KEY AUTOINCREMENT,
  full_name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  active_course_id TEXT NULL,
  is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (active_course_id) REFERENCES courses(course_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS course_enrollments (
  enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  course_id TEXT NOT NULL,
  enrolled_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  coins INTEGER NOT NULL DEFAULT 0 CHECK (coins >= 0),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (user_id, course_id),
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS weekly_assignments (
  assignment_id INTEGER PRIMARY KEY AUTOINCREMENT,
  course_id TEXT NOT NULL,
  week_number INTEGER NOT NULL CHECK (week_number BETWEEN 1 AND 52),
  title TEXT NOT NULL,
  topic TEXT NOT NULL,
  quick_activity TEXT NOT NULL,
  lesson_content_json TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (course_id, week_number),
  FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quiz_questions (
  question_id INTEGER PRIMARY KEY AUTOINCREMENT,
  assignment_id INTEGER NOT NULL,
  position INTEGER NOT NULL,
  question_text TEXT NOT NULL,
  options_json TEXT NOT NULL,
  correct_option INTEGER NOT NULL CHECK (correct_option >= 0),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (assignment_id, position),
  FOREIGN KEY (assignment_id) REFERENCES weekly_assignments(assignment_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS weekly_progress (
  progress_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  enrollment_id INTEGER NOT NULL,
  assignment_id INTEGER NOT NULL,
  last_score REAL NOT NULL DEFAULT 0,
  best_score REAL NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  completed_at TEXT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (enrollment_id, assignment_id),
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (enrollment_id) REFERENCES course_enrollments(enrollment_id) ON DELETE CASCADE,
  FOREIGN KEY (assignment_id) REFERENCES weekly_assignments(assignment_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quiz_attempts (
  attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  enrollment_id INTEGER NOT NULL,
  assignment_id INTEGER NOT NULL,
  score REAL NOT NULL,
  correct_answers INTEGER NOT NULL CHECK (correct_answers >= 0),
  total_questions INTEGER NOT NULL CHECK (total_questions > 0),
  passed INTEGER NOT NULL DEFAULT 0 CHECK (passed IN (0, 1)),
  answers_json TEXT NOT NULL,
  submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (enrollment_id) REFERENCES course_enrollments(enrollment_id) ON DELETE CASCADE,
  FOREIGN KEY (assignment_id) REFERENCES weekly_assignments(assignment_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reward_claims (
  claim_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  enrollment_id INTEGER NOT NULL,
  milestone_week INTEGER NOT NULL CHECK (milestone_week IN (12, 24, 36, 48)),
  coins INTEGER NOT NULL DEFAULT 200 CHECK (coins > 0),
  claimed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (enrollment_id, milestone_week),
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (enrollment_id) REFERENCES course_enrollments(enrollment_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS notification_preferences (
  user_id INTEGER PRIMARY KEY,
  enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS referral_codes (
  referral_code_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL UNIQUE,
  code TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS referrals (
  referral_id INTEGER PRIMARY KEY AUTOINCREMENT,
  referrer_user_id INTEGER NOT NULL,
  referred_user_id INTEGER NOT NULL UNIQUE,
  referral_code TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'registered'
    CHECK (status IN ('registered', 'qualified', 'rewarded')),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (referrer_user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (referred_user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_enrollment_user ON course_enrollments(user_id);
CREATE INDEX IF NOT EXISTS idx_progress_user ON weekly_progress(user_id);
CREATE INDEX IF NOT EXISTS idx_attempt_user_date ON quiz_attempts(user_id, submitted_at);
CREATE INDEX IF NOT EXISTS idx_attempt_assignment ON quiz_attempts(assignment_id);


-- Public website enquiry forms
CREATE TABLE IF NOT EXISTS career_applications (
  application_id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL,
  job_title TEXT NOT NULL,
  full_name TEXT NOT NULL,
  email TEXT NOT NULL COLLATE NOCASE,
  phone TEXT NOT NULL,
  experience TEXT NOT NULL,
  portfolio_url TEXT NOT NULL DEFAULT '',
  cover_note TEXT NOT NULL DEFAULT '',
  submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_career_applications_email
  ON career_applications(email, submitted_at);

CREATE TABLE IF NOT EXISTS partnership_enquiries (
  enquiry_id INTEGER PRIMARY KEY AUTOINCREMENT,
  full_name TEXT NOT NULL,
  email TEXT NOT NULL COLLATE NOCASE,
  country_code TEXT NOT NULL,
  phone TEXT NOT NULL,
  enquiry_type TEXT NOT NULL,
  enquiry_other TEXT NOT NULL DEFAULT '',
  organisation TEXT NOT NULL,
  designation TEXT NOT NULL,
  training TEXT NOT NULL,
  training_other TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_partnership_enquiries_email
  ON partnership_enquiries(email, submitted_at);

CREATE TABLE IF NOT EXISTS demo_feedback (
    sid VARCHAR(64) PRIMARY KEY, idem VARCHAR(128) NOT NULL UNIQUE,
    digest CHAR(64) NOT NULL, content JSON NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS students (
    id VARCHAR(64) PRIMARY KEY,
    profile LONGTEXT NOT NULL,
    status VARCHAR(40) NOT NULL CHECK (status IN ('pending_assessment', 'active', 'archived')),
    current_habits LONGTEXT,
    habits_updated_at VARCHAR(40)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS assessments (
    id VARCHAR(128) PRIMARY KEY,
    student_id VARCHAR(64) NOT NULL,
    status VARCHAR(40) NOT NULL CHECK (status IN ('draft', 'archived')),
    data LONGTEXT NOT NULL,
    updated_at VARCHAR(40) NOT NULL,
    UNIQUE (student_id, status),
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS baseline_snapshots (
    student_id VARCHAR(64) PRIMARY KEY,
    snapshot LONGTEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS student_events (
    source_id VARCHAR(128) PRIMARY KEY,
    student_id VARCHAR(64) NOT NULL,
    occurred_at VARCHAR(40) NOT NULL,
    event LONGTEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id),
    INDEX student_event_order (student_id, occurred_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    `key` VARCHAR(128) PRIMARY KEY,
    digest LONGTEXT NOT NULL,
    response LONGTEXT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS consultations (
    student_id VARCHAR(64) PRIMARY KEY,
    course_recommendations_json LONGTEXT NOT NULL,
    open_questions_json LONGTEXT NOT NULL,
    notes LONGTEXT NOT NULL,
    updated_by LONGTEXT NOT NULL,
    updated_at VARCHAR(40) NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS learning_plans (
    id VARCHAR(128) PRIMARY KEY,
    student_id VARCHAR(64) NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    subject VARCHAR(128) NOT NULL,
    title LONGTEXT NOT NULL,
    status VARCHAR(40) NOT NULL CHECK (status IN ('draft', 'confirmed', 'superseded')),
    stages_json LONGTEXT NOT NULL,
    created_from VARCHAR(40) NOT NULL CHECK (created_from IN ('manual', 'assessment', 'ai_draft')),
    adjustment_reason LONGTEXT NOT NULL,
    created_by LONGTEXT NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    confirmed_at VARCHAR(40),
    confirmed_by LONGTEXT,
    UNIQUE (student_id, version),
    FOREIGN KEY (student_id) REFERENCES students(id),
    UNIQUE KEY one_current_plan (student_id, (CASE WHEN status IN ('draft','confirmed') THEN status END))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS knowledge_catalog (
    code VARCHAR(128) PRIMARY KEY, subject VARCHAR(128) NOT NULL, grade LONGTEXT NOT NULL, module LONGTEXT NOT NULL,
    label LONGTEXT NOT NULL, description LONGTEXT NOT NULL, sort_order INTEGER NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS student_kp_history (
    id VARCHAR(128) PRIMARY KEY, student_id VARCHAR(64) NOT NULL,
    kp_code VARCHAR(128) NOT NULL, occurred_at VARCHAR(40) NOT NULL,
    source_kind VARCHAR(40) NOT NULL CHECK (source_kind IN ('feedback', 'assessment', 'exam', 'practice')),
    source_id VARCHAR(128) NOT NULL, taught INTEGER CHECK (taught IN (0, 1)),
    self_report VARCHAR(40) NOT NULL CHECK (self_report IN ('understood', 'not_understood', 'unexpressed', 'no_record')),
    teacher_judgment VARCHAR(40) NOT NULL CHECK (teacher_judgment IN ('mastered', 'partial', 'weak', 'unrated', 'no_record')),
    check_correct INTEGER, check_total INTEGER, quote LONGTEXT NOT NULL, note LONGTEXT NOT NULL,
    CHECK ((check_correct IS NULL AND check_total IS NULL) OR
           (check_correct IS NOT NULL AND check_total IS NOT NULL AND
            check_total > 0 AND check_correct BETWEEN 0 AND check_total)),
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (kp_code) REFERENCES knowledge_catalog(code),
    INDEX mastery_history_student (student_id, kp_code, occurred_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS exam_calendar (
    id VARCHAR(128) PRIMARY KEY, title LONGTEXT NOT NULL,
    exam_type VARCHAR(40) NOT NULL CHECK (exam_type IN ('midterm_1', 'final_1', 'midterm_2', 'final_2', 'monthly', 'mock', 'zhongkao', 'gaokao')),
    exam_date VARCHAR(40) NOT NULL, academic_year LONGTEXT NOT NULL, region LONGTEXT NOT NULL,
    school LONGTEXT NOT NULL, grade LONGTEXT NOT NULL, subjects_json LONGTEXT NOT NULL,
    status VARCHAR(40) NOT NULL CHECK (status IN ('upcoming', 'ongoing', 'completed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS exam_papers (
    exam_id VARCHAR(128) NOT NULL,
    student_id VARCHAR(64) NOT NULL, subject VARCHAR(128) NOT NULL,
    score DOUBLE, full_score DOUBLE NOT NULL CHECK (full_score > 0),
    ocr_mode VARCHAR(40) NOT NULL CHECK (ocr_mode IN ('mock_fallback', 'llm', 'manual')),
    source_name LONGTEXT NOT NULL, questions_json LONGTEXT NOT NULL,
    parent_report_approved INTEGER NOT NULL DEFAULT 0 CHECK (parent_report_approved IN (0, 1)),
    approved_by LONGTEXT, approved_at VARCHAR(40), updated_at VARCHAR(40) NOT NULL,
    CHECK (score IS NULL OR score BETWEEN 0 AND full_score),
    PRIMARY KEY (exam_id, student_id, subject),
    FOREIGN KEY (exam_id) REFERENCES exam_calendar(id),
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS error_remediations (
    id VARCHAR(128) PRIMARY KEY, student_id VARCHAR(64) NOT NULL, exam_id VARCHAR(128) NOT NULL, subject VARCHAR(128) NOT NULL,
    q_no LONGTEXT NOT NULL, kp_code VARCHAR(128) NOT NULL, kp_label LONGTEXT NOT NULL, error_reason LONGTEXT NOT NULL,
    assigned_teacher LONGTEXT NOT NULL,
    status VARCHAR(40) NOT NULL CHECK (status IN ('pending', 're_taught', 'retesting_d3', 'retesting_d7',
                                          'retesting_d14', 'mastered')),
    schedule_days_json LONGTEXT NOT NULL, retest_todos_json LONGTEXT NOT NULL, variation_note LONGTEXT NOT NULL,
    created_at VARCHAR(40) NOT NULL, updated_at VARCHAR(40) NOT NULL,
    FOREIGN KEY (exam_id, student_id, subject) REFERENCES exam_papers(exam_id, student_id, subject),
    INDEX remediation_paper (exam_id, student_id, subject)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS exam_review_evidence (
    id VARCHAR(128) PRIMARY KEY, student_id VARCHAR(64) NOT NULL,
    kp_code VARCHAR(128) NOT NULL, occurred_at VARCHAR(40) NOT NULL,
    evidence_json LONGTEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (kp_code) REFERENCES knowledge_catalog(code),
    INDEX review_evidence_student (student_id, occurred_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS exam_reminder_rules (
    id VARCHAR(128) PRIMARY KEY, code VARCHAR(128) NOT NULL UNIQUE, label LONGTEXT NOT NULL,
    offset_days INTEGER NOT NULL, enabled INTEGER NOT NULL CHECK (enabled IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS exam_submissions (
    exam_id VARCHAR(128) NOT NULL, student_id VARCHAR(64) NOT NULL,
    subject VARCHAR(128) NOT NULL, status VARCHAR(40) NOT NULL CHECK (status IN ('missing', 'uploaded', 'analyzed', 'communicated')),
    score DOUBLE, full_score DOUBLE, updated_at VARCHAR(40) NOT NULL, note LONGTEXT NOT NULL,
    PRIMARY KEY (exam_id, student_id, subject),
    FOREIGN KEY (exam_id) REFERENCES exam_calendar(id),
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS meetings (
    id VARCHAR(128) PRIMARY KEY, student_id VARCHAR(64) NOT NULL,
    meeting_date VARCHAR(40) NOT NULL, date_from LONGTEXT, date_to LONGTEXT, briefing_json LONGTEXT,
    transcript LONGTEXT, extracted_json LONGTEXT, mode VARCHAR(40) NOT NULL, created_by LONGTEXT NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id),
    INDEX meetings_student (student_id, meeting_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS promises (
    id VARCHAR(128) PRIMARY KEY, student_id VARCHAR(64) NOT NULL,
    meeting_id VARCHAR(128) NOT NULL, content LONGTEXT NOT NULL, owner LONGTEXT, due_on LONGTEXT,
    status VARCHAR(40) NOT NULL CHECK (status IN ('open', 'in_progress', 'done')),
    created_at VARCHAR(40) NOT NULL, updated_at VARCHAR(40) NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (meeting_id) REFERENCES meetings(id),
    INDEX promises_student (student_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS monthly_reports (
    student_id VARCHAR(64) NOT NULL, month VARCHAR(40) NOT NULL,
    report_json LONGTEXT NOT NULL, mode VARCHAR(40) NOT NULL, created_at VARCHAR(40) NOT NULL,
    PRIMARY KEY (student_id, month),
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS student_packages (
    id VARCHAR(128) PRIMARY KEY, student_id VARCHAR(64) NOT NULL, subjects_json LONGTEXT NOT NULL,
    remaining_lessons DOUBLE NOT NULL, weekly_rate DOUBLE NOT NULL CHECK (weekly_rate > 0),
    unit LONGTEXT NOT NULL, as_of LONGTEXT NOT NULL, source LONGTEXT NOT NULL,
    goal_reached INTEGER NOT NULL CHECK (goal_reached IN (0, 1)),
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS student_closures (
    student_id VARCHAR(64) PRIMARY KEY,
    final_outcome LONGTEXT NOT NULL, reason LONGTEXT NOT NULL, parent_feedback LONGTEXT NOT NULL,
    referral_info LONGTEXT NOT NULL, closed_at VARCHAR(40) NOT NULL, closed_by LONGTEXT NOT NULL,
    reopened_at VARCHAR(40), reopened_by LONGTEXT,
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS student_closure_history (
    id INTEGER PRIMARY KEY AUTO_INCREMENT, student_id VARCHAR(64) NOT NULL, record_json LONGTEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS teacher_handovers (
    id VARCHAR(128) PRIMARY KEY, student_id VARCHAR(64) NOT NULL,
    from_teacher LONGTEXT NOT NULL, to_teacher LONGTEXT NOT NULL, reason LONGTEXT NOT NULL,
    report_json LONGTEXT NOT NULL, created_by LONGTEXT NOT NULL, created_at VARCHAR(40) NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id),
    INDEX handovers_student (student_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS lesson_attendance (
    lesson_id VARCHAR(128) NOT NULL, student_id VARCHAR(64) NOT NULL, occurred_on VARCHAR(40) NOT NULL,
    attendance VARCHAR(40) NOT NULL CHECK (attendance IN ('present', 'absent')),
    PRIMARY KEY (lesson_id, student_id),
    FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TRIGGER IF NOT EXISTS baseline_no_update BEFORE UPDATE ON baseline_snapshots
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'baseline is immutable';

CREATE TRIGGER IF NOT EXISTS baseline_no_delete BEFORE DELETE ON baseline_snapshots
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'baseline is immutable';

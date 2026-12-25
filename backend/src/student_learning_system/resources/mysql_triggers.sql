CREATE TRIGGER IF NOT EXISTS baseline_no_update BEFORE UPDATE ON baseline_snapshots
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'baseline is immutable';

CREATE TRIGGER IF NOT EXISTS baseline_no_delete BEFORE DELETE ON baseline_snapshots
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'baseline is immutable';

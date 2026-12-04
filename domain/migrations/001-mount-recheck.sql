-- Physical mount frames, their re-inspections, and the cloth/frame pairings that
-- actually performed.  The root schema records cloth evidence only; a frame that
-- slipped is therefore not tracked anywhere else.
CREATE TABLE IF NOT EXISTS mount_frames(
  code TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  rig_family TEXT NOT NULL CHECK(rig_family IN ('rail','stand')),
  state TEXT NOT NULL CHECK(state IN ('available','held','in_use','withdrawn')),
  version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS frame_checks(
  reference TEXT PRIMARY KEY,
  frame TEXT NOT NULL REFERENCES mount_frames(code),
  observed INTEGER NOT NULL,
  rig_family TEXT NOT NULL CHECK(rig_family IN ('rail','stand')),
  fit BOOLEAN NOT NULL CHECK(fit IN (0,1))
);
CREATE TABLE IF NOT EXISTS mount_records(
  reference TEXT PRIMARY KEY,
  docket TEXT REFERENCES stage_dockets(code),
  cloth TEXT NOT NULL REFERENCES wind_cloths(code),
  frame TEXT NOT NULL REFERENCES mount_frames(code),
  position TEXT NOT NULL REFERENCES shore_positions(code),
  bulletin TEXT NOT NULL REFERENCES wind_bulletins(code),
  observed INTEGER NOT NULL,
  outcome TEXT NOT NULL CHECK(outcome IN ('normal','slack')),
  source TEXT NOT NULL CHECK(source IN ('performance','late_field')),
  gust REAL NOT NULL CHECK(gust BETWEEN 0 AND 50)
);
CREATE INDEX IF NOT EXISTS frame_mount_history ON mount_records(frame,observed);
CREATE INDEX IF NOT EXISTS cloth_mount_history ON mount_records(cloth,observed);

-- A signed display now names the physical frame it borrowed.
ALTER TABLE reshuffle_signatures ADD COLUMN frame TEXT;

CREATE TABLE shore_positions(
  code TEXT PRIMARY KEY, sector TEXT NOT NULL, label TEXT NOT NULL, orientation INTEGER NOT NULL CHECK(orientation BETWEEN 0 AND 359),
  capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 100), shelter TEXT NOT NULL CHECK(shelter IN ('open','baffle')),
  state TEXT NOT NULL CHECK(state IN ('ready','held','withdrawn')), version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE post_uses(
  position TEXT NOT NULL REFERENCES shore_positions(code),
  purpose TEXT NOT NULL CHECK(purpose IN ('backdrop','directional')), PRIMARY KEY(position,purpose)
);
CREATE TABLE wind_cloths(
  code TEXT PRIMARY KEY, purpose TEXT NOT NULL CHECK(purpose IN ('backdrop','directional')),
  max_gust REAL NOT NULL CHECK(max_gust>0), max_crosswind REAL NOT NULL CHECK(max_crosswind>0 AND max_crosswind<=max_gust),
  rig_family TEXT NOT NULL CHECK(rig_family IN ('rail','stand')), state TEXT NOT NULL CHECK(state IN ('stored','held','mounted')),
  version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE cloth_checks(
  reference TEXT PRIMARY KEY, cloth TEXT NOT NULL REFERENCES wind_cloths(code),
  observed INTEGER NOT NULL, rig_family TEXT NOT NULL CHECK(rig_family IN ('rail','stand')),
  fit BOOLEAN NOT NULL CHECK(fit IN (0,1)), fabric_dry BOOLEAN NOT NULL CHECK(fabric_dry IN (0,1))
);
CREATE TABLE position_rigs(
  position TEXT NOT NULL REFERENCES shore_positions(code),
  rig_family TEXT NOT NULL CHECK(rig_family IN ('rail','stand')), PRIMARY KEY(position,rig_family)
);
CREATE TABLE wind_bulletins(
  code TEXT PRIMARY KEY, sector TEXT NOT NULL, starts INTEGER NOT NULL, ends INTEGER NOT NULL CHECK(ends>starts),
  observed INTEGER NOT NULL, direction INTEGER NOT NULL CHECK(direction BETWEEN 0 AND 359),
  gust REAL NOT NULL CHECK(gust BETWEEN 0 AND 50), version INTEGER NOT NULL CHECK(version>0),
  UNIQUE(sector,version)
);
CREATE TABLE stage_dockets(
  code TEXT PRIMARY KEY, cloth TEXT NOT NULL REFERENCES wind_cloths(code),
  starts INTEGER NOT NULL, ends INTEGER NOT NULL CHECK(ends>starts),
  crowd INTEGER NOT NULL CHECK(crowd BETWEEN 1 AND 100), origin_sector TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'waiting' CHECK(state IN ('waiting','confirmed','cancelled','closed'))
);
CREATE TABLE stage_observations(
  event_ref TEXT PRIMARY KEY, position TEXT NOT NULL REFERENCES shore_positions(code),
  purpose TEXT NOT NULL CHECK(purpose IN ('backdrop','directional')), seen_at INTEGER NOT NULL,
  gust REAL NOT NULL CHECK(gust>=0), retained BOOLEAN NOT NULL CHECK(retained IN (0,1))
);
CREATE INDEX venue_observations ON stage_observations(position,purpose,seen_at);
CREATE TABLE site_obstructions(
  code TEXT PRIMARY KEY, position TEXT NOT NULL REFERENCES shore_positions(code), starts INTEGER NOT NULL, ends INTEGER NOT NULL,
  occupants INTEGER NOT NULL CHECK(occupants>=1), state TEXT NOT NULL CHECK(state IN ('active','cleared')),
  CHECK(ends>starts)
);
CREATE TABLE reroute_quotes(
  code TEXT PRIMARY KEY, docket TEXT NOT NULL REFERENCES stage_dockets(code),
  as_of INTEGER NOT NULL, max_places INTEGER NOT NULL, snapshot TEXT NOT NULL, quote_json TEXT NOT NULL
);
CREATE TABLE field_markers(
  code TEXT PRIMARY KEY, docket TEXT NOT NULL REFERENCES stage_dockets(code),
  destination TEXT NOT NULL REFERENCES shore_positions(code), bulletin TEXT NOT NULL REFERENCES wind_bulletins(code),
  observed INTEGER NOT NULL, verified_available BOOLEAN NOT NULL CHECK(verified_available IN (0,1)),
  fitting_purpose TEXT NOT NULL CHECK(fitting_purpose IN ('backdrop','directional'))
);
CREATE TABLE reshuffle_signatures(
  code TEXT PRIMARY KEY, docket TEXT NOT NULL UNIQUE REFERENCES stage_dockets(code), destination TEXT NOT NULL REFERENCES shore_positions(code),
  quote TEXT NOT NULL REFERENCES reroute_quotes(code), marker TEXT NOT NULL UNIQUE REFERENCES field_markers(code),
  signed_at INTEGER NOT NULL
);
CREATE TABLE stage_clearances(
  docket TEXT PRIMARY KEY REFERENCES reshuffle_signatures(docket),
  reference TEXT NOT NULL UNIQUE, happened INTEGER NOT NULL, turnout INTEGER NOT NULL CHECK(turnout>=0),
  retained BOOLEAN NOT NULL CHECK(retained IN (0,1))
);
CREATE TABLE shore_desk_events(
  id INTEGER PRIMARY KEY, subject TEXT NOT NULL, transition TEXT NOT NULL, detail TEXT NOT NULL
);

CREATE TABLE aca_release_gate (
    id TINYINT PRIMARY KEY,
    protocol TINYINT NOT NULL,
    state ENUM('open', 'draining', 'fenced') NOT NULL,
    owner VARCHAR(96)
) ENGINE=InnoDB;

CREATE TABLE aca_release_inflight (
    id VARCHAR(36) PRIMARY KEY,
    kind ENUM('work', 'keepalive_reconciled') NOT NULL,
    component VARCHAR(16) NOT NULL,
    started_at DATETIME(6) NOT NULL
) ENGINE=InnoDB;

INSERT INTO aca_release_gate (id, protocol, state, owner)
VALUES (1, 2, 'open', NULL);

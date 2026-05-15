"""SQLite persistence for Demo v3 runs."""

from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    case_key TEXT NOT NULL,
    source_domain TEXT,
    target_domain TEXT,
    requester_name TEXT NOT NULL,
    requester_domain TEXT NOT NULL,
    requester_role TEXT NOT NULL,
    authorization_decision TEXT,
    authorized INTEGER,
    policy_hash TEXT,
    authorization_hash TEXT,
    receiver_key_fingerprint TEXT,
    stored_phase_count INTEGER,
    stored_artifact_count INTEGER,
    run_dir TEXT NOT NULL,
    input_sha256 TEXT NOT NULL,
    output_sha256 TEXT NOT NULL,
    matched INTEGER NOT NULL,
    blockchain_status TEXT NOT NULL,
    blockchain_backend TEXT,
    blockchain_chain_id TEXT,
    blockchain_contract_address TEXT,
    blockchain_error TEXT
);

CREATE TABLE IF NOT EXISTS phase_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    phase_order INTEGER NOT NULL,
    phase_name TEXT NOT NULL,
    operation TEXT NOT NULL,
    time_ms REAL NOT NULL,
    real_or_proxy TEXT NOT NULL,
    status TEXT NOT NULL,
    blockchain_tx_hash TEXT,
    blockchain_block_number INTEGER,
    blockchain_gas_used TEXT,
    detail_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    artifact_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    category TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS patient_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    patient_name TEXT NOT NULL,
    age INTEGER,
    gender TEXT,
    home_domain TEXT NOT NULL,
    ward TEXT,
    device_id TEXT,
    diagnosis TEXT,
    record_summary TEXT,
    vitals_json TEXT NOT NULL,
    medications_json TEXT NOT NULL,
    allergies_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS request_contexts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    requester_name TEXT NOT NULL,
    requester_domain TEXT NOT NULL,
    requester_role TEXT NOT NULL,
    required_specialty TEXT,
    purpose TEXT,
    authorized INTEGER NOT NULL,
    authorization_decision TEXT NOT NULL,
    decision_reasons_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policy_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    required_specialty TEXT,
    data_classification TEXT,
    policy_size_l INTEGER,
    allowed_domains_json TEXT NOT NULL,
    allowed_roles_json TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    authorization_hash TEXT NOT NULL,
    verified_request_signature INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS lifecycle_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    event_order INTEGER NOT NULL,
    stage_name TEXT NOT NULL,
    actor_domain TEXT NOT NULL,
    actor_label TEXT NOT NULL,
    state TEXT NOT NULL,
    notes_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS integrity_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    merkle_root TEXT NOT NULL,
    artifact_count INTEGER NOT NULL,
    ciphertext_sha256 TEXT NOT NULL,
    authorization_hash TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    artifact_hashes_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tee_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL,
    enclave_label TEXT NOT NULL,
    attestation_mode TEXT NOT NULL,
    protected_operations_json TEXT NOT NULL,
    protected_inputs_json TEXT NOT NULL,
    protected_outputs_json TEXT NOT NULL,
    plaintext_exposed INTEGER NOT NULL
);
"""

RUNS_MIGRATIONS = {
    "source_domain": "ALTER TABLE runs ADD COLUMN source_domain TEXT",
    "target_domain": "ALTER TABLE runs ADD COLUMN target_domain TEXT",
    "authorization_decision": "ALTER TABLE runs ADD COLUMN authorization_decision TEXT",
    "authorized": "ALTER TABLE runs ADD COLUMN authorized INTEGER",
    "policy_hash": "ALTER TABLE runs ADD COLUMN policy_hash TEXT",
    "authorization_hash": "ALTER TABLE runs ADD COLUMN authorization_hash TEXT",
    "receiver_key_fingerprint": "ALTER TABLE runs ADD COLUMN receiver_key_fingerprint TEXT",
    "stored_phase_count": "ALTER TABLE runs ADD COLUMN stored_phase_count INTEGER",
    "stored_artifact_count": "ALTER TABLE runs ADD COLUMN stored_artifact_count INTEGER",
}


def connect_db(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path: Path) -> None:
    with connect_db(db_path) as connection:
        connection.executescript(SCHEMA)
        existing_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(runs)").fetchall()
        }
        for column_name, ddl in RUNS_MIGRATIONS.items():
            if column_name not in existing_columns:
                connection.execute(ddl)
        connection.commit()


def insert_run(
    connection: sqlite3.Connection,
    run_row,
    phase_rows,
    artifact_rows,
    patient_row=None,
    request_row=None,
    policy_row=None,
    lifecycle_rows=None,
    integrity_row=None,
    tee_row=None,
) -> None:
    run_uuid = run_row["run_uuid"]
    connection.execute(
        """
        INSERT INTO runs (
            run_uuid, created_at, case_key, source_domain, target_domain,
            requester_name, requester_domain, requester_role, authorization_decision,
            authorized, policy_hash, authorization_hash, receiver_key_fingerprint,
            stored_phase_count, stored_artifact_count, run_dir, input_sha256,
            output_sha256, matched, blockchain_status, blockchain_backend,
            blockchain_chain_id, blockchain_contract_address, blockchain_error
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_row["run_uuid"],
            run_row["created_at"],
            run_row["case_key"],
            run_row.get("source_domain"),
            run_row.get("target_domain"),
            run_row["requester_name"],
            run_row["requester_domain"],
            run_row["requester_role"],
            run_row.get("authorization_decision"),
            int(bool(run_row.get("authorized"))),
            run_row.get("policy_hash"),
            run_row.get("authorization_hash"),
            run_row.get("receiver_key_fingerprint"),
            run_row.get("stored_phase_count"),
            run_row.get("stored_artifact_count"),
            run_row["run_dir"],
            run_row["input_sha256"],
            run_row["output_sha256"],
            int(bool(run_row["matched"])),
            run_row["blockchain_status"],
            run_row.get("blockchain_backend"),
            run_row.get("blockchain_chain_id"),
            run_row.get("blockchain_contract_address"),
            run_row.get("blockchain_error"),
        ),
    )

    connection.executemany(
        """
        INSERT INTO phase_events (
            run_uuid, phase_order, phase_name, operation, time_ms, real_or_proxy,
            status, blockchain_tx_hash, blockchain_block_number, blockchain_gas_used,
            detail_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                run_uuid,
                row["phase_order"],
                row["phase_name"],
                row["operation"],
                row["time_ms"],
                row["real_or_proxy"],
                row["status"],
                row.get("blockchain_tx_hash"),
                row.get("blockchain_block_number"),
                row.get("blockchain_gas_used"),
                row["detail_json"],
            )
            for row in phase_rows
        ],
    )

    connection.executemany(
        """
        INSERT INTO artifacts (run_uuid, artifact_name, file_path, sha256, category)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (
                run_uuid,
                row["artifact_name"],
                row["file_path"],
                row["sha256"],
                row["category"],
            )
            for row in artifact_rows
        ],
    )

    if patient_row:
        connection.execute(
            """
            INSERT INTO patient_snapshots (
                run_uuid, patient_id, patient_name, age, gender, home_domain, ward,
                device_id, diagnosis, record_summary, vitals_json, medications_json,
                allergies_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_uuid,
                patient_row["patient_id"],
                patient_row["patient_name"],
                patient_row.get("age"),
                patient_row.get("gender"),
                patient_row["home_domain"],
                patient_row.get("ward"),
                patient_row.get("device_id"),
                patient_row.get("diagnosis"),
                patient_row.get("record_summary"),
                patient_row["vitals_json"],
                patient_row["medications_json"],
                patient_row["allergies_json"],
            ),
        )

    if request_row:
        connection.execute(
            """
            INSERT INTO request_contexts (
                run_uuid, requester_name, requester_domain, requester_role,
                required_specialty, purpose, authorized, authorization_decision,
                decision_reasons_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_uuid,
                request_row["requester_name"],
                request_row["requester_domain"],
                request_row["requester_role"],
                request_row.get("required_specialty"),
                request_row.get("purpose"),
                int(bool(request_row.get("authorized"))),
                request_row["authorization_decision"],
                request_row["decision_reasons_json"],
            ),
        )

    if policy_row:
        connection.execute(
            """
            INSERT INTO policy_snapshots (
                run_uuid, required_specialty, data_classification, policy_size_l,
                allowed_domains_json, allowed_roles_json, policy_hash,
                authorization_hash, verified_request_signature
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_uuid,
                policy_row.get("required_specialty"),
                policy_row.get("data_classification"),
                policy_row.get("policy_size_l"),
                policy_row["allowed_domains_json"],
                policy_row["allowed_roles_json"],
                policy_row["policy_hash"],
                policy_row["authorization_hash"],
                int(bool(policy_row.get("verified_request_signature"))),
            ),
        )

    if lifecycle_rows:
        connection.executemany(
            """
            INSERT INTO lifecycle_events (
                run_uuid, event_order, stage_name, actor_domain, actor_label,
                state, notes_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_uuid,
                    row["event_order"],
                    row["stage_name"],
                    row["actor_domain"],
                    row["actor_label"],
                    row["state"],
                    row["notes_json"],
                )
                for row in lifecycle_rows
            ],
        )

    if integrity_row:
        connection.execute(
            """
            INSERT INTO integrity_snapshots (
                run_uuid, merkle_root, artifact_count, ciphertext_sha256,
                authorization_hash, policy_hash, artifact_hashes_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_uuid,
                integrity_row["merkle_root"],
                integrity_row["artifact_count"],
                integrity_row["ciphertext_sha256"],
                integrity_row["authorization_hash"],
                integrity_row["policy_hash"],
                integrity_row["artifact_hashes_json"],
            ),
        )

    if tee_row:
        connection.execute(
            """
            INSERT INTO tee_snapshots (
                run_uuid, enclave_label, attestation_mode, protected_operations_json,
                protected_inputs_json, protected_outputs_json, plaintext_exposed
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_uuid,
                tee_row["enclave_label"],
                tee_row["attestation_mode"],
                tee_row["protected_operations_json"],
                tee_row["protected_inputs_json"],
                tee_row["protected_outputs_json"],
                int(bool(tee_row["plaintext_exposed"])),
            ),
        )

    connection.commit()


def list_recent_runs(connection: sqlite3.Connection, limit: int = 6):
    return connection.execute(
        """
        SELECT run_uuid, created_at, case_key, source_domain, target_domain,
               requester_name, requester_domain, requester_role,
               authorization_decision, authorized, matched, blockchain_status,
               stored_phase_count, stored_artifact_count
        FROM runs
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def get_run(connection: sqlite3.Connection, run_uuid: str):
    return connection.execute(
        "SELECT * FROM runs WHERE run_uuid = ?",
        (run_uuid,),
    ).fetchone()

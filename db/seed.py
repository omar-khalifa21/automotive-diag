from __future__ import annotations

import os
import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "db" / "obd_codes.db"


SEED_CODES: list[tuple[str, str, str, str, str]] = [
    (
        "P0101",
        "Powertrain",
        "Mass or volume air flow sensor range/performance problem",
        "dirty MAF sensor; intake air leak; clogged air filter; rough idle; hesitation; check engine light",
        "medium",
    ),
    (
        "P0113",
        "Powertrain",
        "Intake air temperature sensor circuit high input",
        "open IAT sensor circuit; unplugged intake temperature sensor; damaged wiring; hard start; poor fuel economy",
        "medium",
    ),
    (
        "P0128",
        "Powertrain",
        "Coolant thermostat temperature below regulating temperature",
        "stuck-open thermostat; low coolant; faulty coolant temperature sensor; engine runs cold; poor cabin heat",
        "medium",
    ),
    (
        "P0130",
        "Powertrain",
        "Oxygen sensor circuit malfunction bank 1 sensor 1",
        "faulty oxygen sensor; exhaust leak; wiring fault; rich or lean running; check engine light",
        "medium",
    ),
    (
        "P0135",
        "Powertrain",
        "Oxygen sensor heater circuit malfunction bank 1 sensor 1",
        "failed oxygen sensor heater; blown fuse; wiring fault; slow closed-loop operation; emissions failure",
        "medium",
    ),
    (
        "P0171",
        "Powertrain",
        "System too lean bank 1",
        "vacuum leak; dirty MAF sensor; weak fuel pump; clogged injector; rough idle; hesitation; check engine light",
        "high",
    ),
    (
        "P0172",
        "Powertrain",
        "System too rich bank 1",
        "leaking injector; high fuel pressure; faulty MAF sensor; fuel smell; black exhaust smoke; poor fuel economy",
        "high",
    ),
    (
        "P0201",
        "Powertrain",
        "Injector circuit malfunction cylinder 1",
        "open injector circuit; failed injector; damaged engine harness; cylinder 1 misfire; rough running",
        "high",
    ),
    (
        "P0300",
        "Powertrain",
        "Random or multiple cylinder misfire detected",
        "worn spark plugs; ignition coil failure; vacuum leak; low fuel pressure; shaking engine; rough idle; flashing check engine light",
        "critical",
    ),
    (
        "P0301",
        "Powertrain",
        "Cylinder 1 misfire detected",
        "failed coil; worn spark plug; low compression; injector issue; engine shaking; rough idle; check engine light",
        "critical",
    ),
    (
        "P0325",
        "Powertrain",
        "Knock sensor 1 circuit malfunction bank 1",
        "failed knock sensor; damaged wiring; engine pinging; reduced power; poor acceleration",
        "medium",
    ),
    (
        "P0335",
        "Powertrain",
        "Crankshaft position sensor A circuit malfunction",
        "failed crankshaft sensor; damaged reluctor wheel; wiring fault; no start; engine stalls; tachometer drops",
        "critical",
    ),
    (
        "P0340",
        "Powertrain",
        "Camshaft position sensor circuit malfunction",
        "failed camshaft sensor; timing issue; wiring fault; extended crank; stall; poor acceleration",
        "high",
    ),
    (
        "P0401",
        "Powertrain",
        "Exhaust gas recirculation flow insufficient detected",
        "blocked EGR passage; failed EGR valve; vacuum control fault; spark knock; emissions failure",
        "medium",
    ),
    (
        "P0420",
        "Powertrain",
        "Catalyst system efficiency below threshold bank 1",
        "worn catalytic converter; exhaust leak; oxygen sensor fault; rotten egg smell; emissions failure",
        "high",
    ),
    (
        "P0442",
        "Powertrain",
        "Evaporative emission system leak detected small leak",
        "loose gas cap; cracked EVAP hose; leaking purge valve; fuel smell; check engine light after refueling",
        "low",
    ),
    (
        "P0455",
        "Powertrain",
        "Evaporative emission system leak detected gross leak",
        "missing gas cap; disconnected EVAP hose; stuck purge valve; strong fuel smell; check engine light",
        "medium",
    ),
    (
        "P0500",
        "Powertrain",
        "Vehicle speed sensor malfunction",
        "failed speed sensor; damaged tone ring; wiring fault; speedometer inoperative; ABS light",
        "medium",
    ),
    (
        "P0505",
        "Powertrain",
        "Idle air control system malfunction",
        "dirty throttle body; failed idle air control valve; vacuum leak; high idle; stalling at idle",
        "medium",
    ),
    (
        "P0700",
        "Powertrain",
        "Transmission control system malfunction",
        "TCM requested MIL; stored transmission code; limp mode; harsh shift; transmission warning",
        "high",
    ),
    (
        "P0715",
        "Powertrain",
        "Input or turbine speed sensor circuit malfunction",
        "failed input speed sensor; transmission wiring fault; harsh shifting; delayed engagement; limp mode",
        "high",
    ),
    (
        "P0740",
        "Powertrain",
        "Torque converter clutch circuit malfunction",
        "failed TCC solenoid; low transmission fluid; valve body fault; shudder; poor fuel economy",
        "high",
    ),
    (
        "B0001",
        "Body",
        "Driver frontal stage 1 deployment control",
        "driver airbag circuit fault; clockspring failure; SRS warning light; open deployment loop",
        "critical",
    ),
    (
        "B0010",
        "Body",
        "Passenger frontal stage 1 deployment control",
        "passenger airbag circuit fault; connector resistance; SRS warning light; deployment loop fault",
        "critical",
    ),
    (
        "B0020",
        "Body",
        "Left side airbag deployment control",
        "side airbag circuit fault; seat connector issue; SRS warning light; impact sensor wiring",
        "critical",
    ),
    (
        "B0050",
        "Body",
        "Driver seat belt sensor",
        "seat belt buckle switch fault; wiring fault; SRS warning light; restraint system warning",
        "high",
    ),
    (
        "B0081",
        "Body",
        "Passenger presence system",
        "passenger occupancy sensor fault; seat calibration issue; SRS warning light; passenger airbag disabled",
        "high",
    ),
    (
        "B0100",
        "Body",
        "Electronic front end sensor 1 performance",
        "front impact sensor fault; damaged sensor wiring; SRS warning light; crash sensor performance",
        "critical",
    ),
    (
        "C0035",
        "Chassis",
        "Left front wheel speed sensor circuit",
        "failed left front wheel speed sensor; damaged hub tone ring; ABS light; traction control light",
        "high",
    ),
    (
        "C0040",
        "Chassis",
        "Right front wheel speed sensor circuit",
        "failed right front wheel speed sensor; damaged hub bearing; ABS light; stability control warning",
        "high",
    ),
    (
        "C0045",
        "Chassis",
        "Left rear wheel speed sensor circuit",
        "failed left rear wheel speed sensor; damaged wiring; ABS light; traction control warning",
        "high",
    ),
    (
        "C0050",
        "Chassis",
        "Right rear wheel speed sensor circuit",
        "failed right rear wheel speed sensor; damaged tone ring; ABS light; traction control warning",
        "high",
    ),
    (
        "C0110",
        "Chassis",
        "Pump motor circuit malfunction",
        "ABS pump motor fault; blown ABS fuse; relay fault; ABS light; hard brake pedal during ABS event",
        "critical",
    ),
    (
        "C0121",
        "Chassis",
        "Valve relay circuit malfunction",
        "ABS valve relay fault; EBCM fault; wiring issue; ABS disabled; traction control disabled",
        "high",
    ),
    (
        "C0131",
        "Chassis",
        "ABS or TCS pressure circuit malfunction",
        "brake pressure sensor fault; ABS module issue; traction control warning; stability warning",
        "high",
    ),
    (
        "C0242",
        "Chassis",
        "Powertrain control module indicated traction control malfunction",
        "PCM torque reduction fault; traction control disabled; ABS module communication issue; stability warning",
        "medium",
    ),
    (
        "U0001",
        "Network",
        "High speed CAN communication bus",
        "CAN bus wiring fault; shorted module; network communication fault; multiple warning lights",
        "critical",
    ),
    (
        "U0073",
        "Network",
        "Control module communication bus off",
        "CAN bus off condition; module short; wiring fault; no communication with modules; multiple lights",
        "critical",
    ),
    (
        "U0100",
        "Network",
        "Lost communication with ECM or PCM",
        "dead ECM; CAN wiring fault; low battery voltage; no start; scan tool cannot communicate with engine module",
        "critical",
    ),
    (
        "U0101",
        "Network",
        "Lost communication with transmission control module",
        "TCM power fault; CAN bus fault; transmission limp mode; no communication with transmission module",
        "high",
    ),
    (
        "U0121",
        "Network",
        "Lost communication with anti-lock brake system control module",
        "ABS module power fault; CAN wiring fault; ABS light; traction control light; scan tool communication fault",
        "high",
    ),
    (
        "U0140",
        "Network",
        "Lost communication with body control module",
        "BCM power fault; CAN wiring fault; inoperative lights; security issue; communication fault",
        "high",
    ),
    (
        "U0155",
        "Network",
        "Lost communication with instrument panel cluster control module",
        "cluster power fault; CAN bus fault; gauges inoperative; warning lights; odometer display issue",
        "medium",
    ),
    (
        "U0401",
        "Network",
        "Invalid data received from ECM or PCM",
        "bad network data; ECM software issue; CAN bus noise; multiple warning lights; drivability concern",
        "high",
    ),
]


def _read_env_file() -> dict[str, str]:
    env_file = PROJECT_ROOT / ".env"
    values: dict[str, str] = {}
    if not env_file.exists():
        return values
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def resolve_db_path() -> Path:
    env_values = _read_env_file()
    configured = os.getenv("DB_PATH") or env_values.get("DB_PATH")
    if not configured:
        return DEFAULT_DB_PATH
    candidate = Path(configured)
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    return candidate


def seed_database(db_path: Path | None = None) -> Path:
    target = db_path or resolve_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS codes (
                code TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                common_causes TEXT NOT NULL,
                severity TEXT NOT NULL
            )
            """
        )
        connection.execute("CREATE INDEX IF NOT EXISTS idx_codes_category ON codes(category)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_codes_severity ON codes(severity)")
        connection.executemany(
            """
            INSERT INTO codes (code, category, description, common_causes, severity)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
                category=excluded.category,
                description=excluded.description,
                common_causes=excluded.common_causes,
                severity=excluded.severity
            """,
            SEED_CODES,
        )
        connection.commit()
    return target


if __name__ == "__main__":
    seeded_path = seed_database()
    print(f"Seeded {len(SEED_CODES)} OBD-II codes into {seeded_path}")

"""Práce se soubory: crash-safe log (flush), binární zámek lock.dat, JSON konfigurace a export."""

import datetime
import json
import os

from src.model import Doctor, HospitalScenario
from src.rules import RuleFactory

UNLOCKED_BYTE = b"\x00"
LOCKED_BYTE = b"\xFF"


def ensure_directory(directory_path: str):
    """Postupně vytvoří chybějící složky pomocí os.mkdir."""
    if len(directory_path) == 0 or os.path.isdir(directory_path):
        return
    parent = os.path.dirname(directory_path)
    if len(parent) > 0 and parent != directory_path and not os.path.isdir(parent):
        ensure_directory(parent)
    if not os.path.isdir(directory_path):
        os.mkdir(directory_path)


class ActivityLogger:
    """Crash-safe záznam činnosti procesů a vláken s okamžitým zápisem na disk (flush)."""

    def __init__(self, log_file_path: str, write_lock=None):
        """Inicializuje logger pro daný soubor a zajistí existenci cílové složky."""
        self.log_file_path = log_file_path
        self._write_lock = write_lock
        ensure_directory(os.path.dirname(os.path.abspath(log_file_path)))

    def log_event(self, actor_name: str, event_type: str, detail: str):
        """Zapíše jeden řádek události na disk pod zámkem a ihned zavolá flush()."""
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"{timestamp} | PID={os.getpid()} | {actor_name} | {event_type} | {detail}\n"
        if self._write_lock is not None:
            with self._write_lock:
                self._append_and_flush(line)
        else:
            self._append_and_flush(line)

    def _append_and_flush(self, line: str):
        """Připojí řádek do souboru a okamžitě vyprázdní výstupní buffer."""
        with open(self.log_file_path, "a", encoding="utf-8") as log_file:
            log_file.write(line)
            log_file.flush()

    def read_recent_lines(self, max_lines: int = 25) -> list:
        """Načte posledních max_lines řádků z logovacího souboru."""
        if not os.path.isfile(self.log_file_path):
            return []
        with open(self.log_file_path, "r", encoding="utf-8") as log_file:
            lines = [line.rstrip("\r\n") for line in log_file]
        return lines[-max_lines:] if len(lines) > max_lines else lines


class InstanceLock:
    """Binární souborový zámek lock.dat (0x00 volno / 0xFF obsazeno) proti dvojímu spuštění."""

    def __init__(self, lock_file_path: str = "lock.dat"):
        """Inicializuje zámek pro zadaný binární soubor."""
        self.lock_file_path = lock_file_path
        self._acquired = False

    def acquire(self, force_unlock: bool = False) -> bool:
        """Uzamkne soubor zápisem bajtu 0xFF, pokud obsahuje 0x00 (nebo při force_unlock)."""
        if not os.path.isfile(self.lock_file_path) or force_unlock:
            self._write_byte(UNLOCKED_BYTE)
        with open(self.lock_file_path, "rb") as lock_file:
            current = lock_file.read(1)
        if len(current) > 0 and current != UNLOCKED_BYTE:
            return False
        self._write_byte(LOCKED_BYTE)
        self._acquired = True
        return True

    def release(self):
        """Uvolní souborový zámek přepsáním bajtu zpět na 0x00."""
        if self._acquired:
            self._write_byte(UNLOCKED_BYTE)
            self._acquired = False

    def _write_byte(self, byte_value: bytes):
        """Zapíše jeden bajt do souboru zámku a okamžitě provede flush()."""
        with open(self.lock_file_path, "wb") as lock_file:
            lock_file.write(byte_value)
            lock_file.flush()


def load_scenario(file_path: str) -> HospitalScenario:
    """Načte a zvaliduje scénář nemocnice včetně pravidel z JSON souboru."""
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"Soubor scénáře nebyl nalezen: {file_path}")
    with open(file_path, "r", encoding="utf-8") as config_file:
        data = json.load(config_file)
    doctors = [Doctor.from_dictionary(entry) for entry in data["doctors"]]
    rules = [RuleFactory.create_rule(entry) for entry in data.get("rules", [])]
    scenario = HospitalScenario(
        data["hospital_name"],
        data["total_days"],
        doctors,
        data.get("start_weekday", 0),
        data.get("weekday_day_doctors", 1),
        data.get("weekend_day_doctors", 1),
        data.get("weekday_night_doctors", 1),
        data.get("weekend_night_doctors", 1),
        data.get("day_qualifications", {}),
        data.get("night_qualifications", {}),
        rules,
    )
    for entry in data.get("rules", []):
        for key in ("doctor_name", "primary_doctor"):
            if entry.get(key) is not None:
                scenario.get_doctor_index(entry[key])
        for partner in entry.get("related_doctors", []):
            scenario.get_doctor_index(partner)
    return scenario


def load_app_settings(file_path: str) -> dict:
    """Načte běhová nastavení aplikace z JSON souboru nebo vrátí výchozí hodnoty."""
    settings = {
        "worker_count": max(1, min(4, os.cpu_count() or 2)),
        "mode": "UNLIMITED",
        "limit_count": 10,
        "timeout_seconds": 15.0,
        "max_stored_schedules": 100,
        "default_scenario": os.path.join("config", "vo1_simple.json"),
    }
    if os.path.isfile(file_path):
        with open(file_path, "r", encoding="utf-8") as settings_file:
            loaded = json.load(settings_file)
        for key in settings:
            if key in loaded:
                settings[key] = loaded[key]
    return settings


def list_scenario_files(config_directory: str = "config") -> list:
    """Vrátí seřazený seznam dostupných JSON scénářů ve složce config."""
    if not os.path.isdir(config_directory):
        return []
    return [
        os.path.join(config_directory, name)
        for name in sorted(os.listdir(config_directory))
        if name.lower().endswith(".json") and name.lower() != "app_settings.json"
    ]


def export_schedules(schedules: list, scenario: HospitalScenario, file_path: str, export_format: str):
    """Exportuje nalezené rozpisy do čitelného souboru TXT nebo strukturovaného JSON."""
    ensure_directory(os.path.dirname(os.path.abspath(file_path)))
    if export_format == "JSON":
        payload = {
            "hospital_name": scenario.hospital_name,
            "exported_schedules_count": len(schedules),
            "schedules": [schedule.to_dictionary(scenario) for schedule in schedules],
        }
        with open(file_path, "w", encoding="utf-8") as output_file:
            json.dump(payload, output_file, indent=2, ensure_ascii=False)
            output_file.flush()
        return

    blocks = [f"*** ROZPIS {index + 1}/{len(schedules)} ***\n{schedules[index].format_for_doctors(scenario)}" for index in range(len(schedules))]
    with open(file_path, "w", encoding="utf-8") as output_file:
        output_file.write("\n\n".join(blocks) + "\n")
        output_file.flush()

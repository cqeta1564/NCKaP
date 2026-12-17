"""Souborové operace: crash-safe log (flush), binární zámek lock.dat a načítání JSON."""

import datetime
import json
import os

from src.model import Doctor, HospitalScenario
from src.rules import create_rule


class ActivityLogger:
    """Zapisuje činnost procesů na disk pod zámkem s okamžitým flush()."""

    def __init__(self, log_file_path: str, write_lock=None):
        """Vytvoří složku pro log a uloží cestu k souboru."""
        self.log_file_path = log_file_path
        self._write_lock = write_lock
        directory = os.path.dirname(os.path.abspath(log_file_path))
        if len(directory) > 0 and not os.path.isdir(directory):
            os.mkdir(directory)

    def log_event(self, actor_name: str, event_type: str, detail: str):
        """Zapíše řádek s časem a PID na disk a okamžitě zavolá flush()."""
        timestamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"{timestamp} | PID={os.getpid()} | {actor_name} | {event_type} | {detail}\n"
        if self._write_lock is not None:
            with self._write_lock:
                self._write_line(line)
        else:
            self._write_line(line)

    def _write_line(self, line: str):
        """Připojí řádek do souboru a vynutí zápis z bufferu na disk."""
        with open(self.log_file_path, "a", encoding="utf-8") as log_file:
            log_file.write(line)
            log_file.flush()

    def read_recent_lines(self, max_lines: int = 20) -> list:
        """Načte posledních max_lines řádků z logu."""
        if not os.path.isfile(self.log_file_path):
            return []
        lines = []
        with open(self.log_file_path, "r", encoding="utf-8") as log_file:
            for line in log_file:
                lines.append(line.rstrip("\r\n"))
        return lines[-max_lines:]


class InstanceLock:
    """Binární zámek lock.dat (0x00 volno / 0xFF zamčeno) proti dvojímu spuštění."""

    def __init__(self, lock_file_path: str = "lock.dat"):
        """Uloží cestu k binárnímu souboru zámku."""
        self.lock_file_path = lock_file_path
        self._acquired = False

    def acquire(self, force_unlock: bool = False) -> bool:
        """Uzamkne soubor bajtem 0xFF, pokud je v něm 0x00 (nebo při force_unlock)."""
        if not os.path.isfile(self.lock_file_path) or force_unlock:
            self._write_byte(b"\x00")
        with open(self.lock_file_path, "rb") as lock_file:
            current = lock_file.read(1)
        if len(current) > 0 and current != b"\x00":
            return False
        self._write_byte(b"\xFF")
        self._acquired = True
        return True

    def release(self):
        """Uvolní zámek zápisem bajtu 0x00."""
        if self._acquired:
            self._write_byte(b"\x00")
            self._acquired = False

    def _write_byte(self, byte_value: bytes):
        """Zapíše jeden bajt na disk a provede flush()."""
        with open(self.lock_file_path, "wb") as lock_file:
            lock_file.write(byte_value)
            lock_file.flush()


def load_scenario(file_path: str) -> HospitalScenario:
    """Načte scénář nemocnice, lékaře a pravidla z JSON souboru."""
    with open(file_path, "r", encoding="utf-8") as config_file:
        data = json.load(config_file)
    doctors = []
    for entry in data["doctors"]:
        doctors.append(Doctor(entry["name"], entry.get("qualifications", []), entry.get("preferred_shift_type", "ANY")))
    rules = []
    for entry in data.get("rules", []):
        rules.append(create_rule(entry))
    return HospitalScenario(
        data["hospital_name"], data["total_days"], doctors, data.get("start_weekday", 0),
        data.get("weekday_day_doctors", 1), data.get("weekend_day_doctors", 1),
        data.get("weekday_night_doctors", 1), data.get("weekend_night_doctors", 1),
        data.get("day_qualifications", {}), data.get("night_qualifications", {}), rules,
    )


def list_scenario_files(config_directory: str = "config") -> list:
    """Vrátí seznam JSON souborů se scénáři ve složce config."""
    files = []
    if os.path.isdir(config_directory):
        for name in sorted(os.listdir(config_directory)):
            if name.lower().endswith(".json") and name.lower() != "app_settings.json":
                files.append(os.path.join(config_directory, name))
    return files

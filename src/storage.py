"""Práce se soubory: crash-safe log (flush), binární zámek lock.dat, JSON a TXT export."""

import datetime
import json
import os

from src.model import Doctor, HospitalScenario
from src.rules import RuleFactory

UNLOCKED_BYTE = b"\x00"
LOCKED_BYTE = b"\xFF"


def ensure_directory(directory_path: str):
    """Vytvoří chybějící složky pomocí os.mkdir."""
    if len(directory_path) == 0 or os.path.isdir(directory_path):
        return
    parent = os.path.dirname(directory_path)
    if len(parent) > 0 and parent != directory_path and not os.path.isdir(parent):
        ensure_directory(parent)
    if not os.path.isdir(directory_path):
        os.mkdir(directory_path)


class ActivityLogger:
    """Zapisuje činnost procesů a vláken na disk pod zámkem s okamžitým flush()."""

    def __init__(self, log_file_path: str, write_lock=None):
        """Uloží cestu k logu a vytvoří cílovou složku."""
        self.log_file_path = log_file_path
        self._write_lock = write_lock
        ensure_directory(os.path.dirname(os.path.abspath(log_file_path)))

    def log_event(self, actor_name: str, event_type: str, detail: str):
        """Zapíše jeden řádek s časem a PID na disk a zavolá flush()."""
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"{timestamp} | PID={os.getpid()} | {actor_name} | {event_type} | {detail}\n"
        if self._write_lock is not None:
            with self._write_lock:
                self._write_line(line)
        else:
            self._write_line(line)

    def _write_line(self, line: str):
        """Připojí řádek do souboru a ihned vyprázdní buffer."""
        with open(self.log_file_path, "a", encoding="utf-8") as log_file:
            log_file.write(line)
            log_file.flush()

    def read_recent_lines(self, max_lines: int = 20) -> list:
        """Vrátí posledních max_lines řádků z logu."""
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
        """Uloží cestu k souboru zámku."""
        self.lock_file_path = lock_file_path
        self._acquired = False

    def acquire(self, force_unlock: bool = False) -> bool:
        """Zkusí zamknout soubor zápisem 0xFF; vrátí False, pokud už běží jiná instance."""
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
        """Uvolní zámek přepsáním bajtu zpět na 0x00."""
        if self._acquired:
            self._write_byte(UNLOCKED_BYTE)
            self._acquired = False

    def _write_byte(self, byte_value: bytes):
        """Zapíše jeden bajt na disk a okamžitě provede flush()."""
        with open(self.lock_file_path, "wb") as lock_file:
            lock_file.write(byte_value)
            lock_file.flush()


def load_scenario(file_path: str) -> HospitalScenario:
    """Načte scénář nemocnice, lékaře a pravidla z JSON souboru."""
    with open(file_path, "r", encoding="utf-8") as config_file:
        data = json.load(config_file)
    doctors = []
    for entry in data["doctors"]:
        doctors.append(Doctor.from_dictionary(entry))
    rules = []
    for entry in data.get("rules", []):
        rules.append(RuleFactory.create_rule(entry))
    return HospitalScenario(
        data["hospital_name"], data["total_days"], doctors, data.get("start_weekday", 0),
        data.get("weekday_day_doctors", 1), data.get("weekend_day_doctors", 1),
        data.get("weekday_night_doctors", 1), data.get("weekend_night_doctors", 1),
        data.get("day_qualifications", {}), data.get("night_qualifications", {}), rules,
    )


def list_scenario_files(config_directory: str = "config") -> list:
    """Vrátí seřazený seznam JSON souborů se scénáři ve složce config."""
    if not os.path.isdir(config_directory):
        return []
    files = []
    for name in sorted(os.listdir(config_directory)):
        if name.lower().endswith(".json") and name.lower() != "app_settings.json":
            files.append(os.path.join(config_directory, name))
    return files


def export_schedules_text(schedules: list, scenario: HospitalScenario, file_path: str):
    """Uloží čitelný přehled nalezených rozpisů do textového souboru."""
    ensure_directory(os.path.dirname(os.path.abspath(file_path)))
    blocks = []
    for index in range(len(schedules)):
        blocks.append(f"*** ROZPIS {index + 1}/{len(schedules)} ***\n{schedules[index].format_for_doctors(scenario)}")
    with open(file_path, "w", encoding="utf-8") as output_file:
        output_file.write("\n\n".join(blocks) + "\n")
        output_file.flush()

"""Modul pro načítání a ukládání scénářů nemocnic i nastavení aplikace ve formátu JSON."""

import json
import os

from src.engine.worker_process import ALLOWED_EXECUTION_MODES, MODE_UNLIMITED
from src.model.doctor import Doctor
from src.model.hospital_scenario import HospitalScenario
from src.rules.rule_factory import RuleFactory
from src.storage.activity_logger import ensure_directory


class ConfigLoader:
    """Načítá a ukládá scénáře nemocnic a běhovou konfiguraci z JSON souborů s validací."""

    @staticmethod
    def load_scenario(file_path: str) -> HospitalScenario:
        """Načte a zvaliduje scénář nemocnice včetně pravidel z JSON souboru."""
        if not os.path.isfile(file_path):
            raise FileNotFoundError(f"Konfigurační soubor scénáře nebyl nalezen: {file_path}")
        with open(file_path, "r", encoding="utf-8") as config_file:
            return ConfigLoader.scenario_from_dictionary(json.load(config_file))

    @staticmethod
    def save_scenario(scenario: HospitalScenario, file_path: str):
        """Uloží scénář nemocnice do čitelného JSON souboru."""
        ensure_directory(os.path.dirname(os.path.abspath(file_path)))
        with open(file_path, "w", encoding="utf-8") as config_file:
            json.dump(ConfigLoader.scenario_to_dictionary(scenario), config_file, indent=2, ensure_ascii=False)
            config_file.flush()

    @staticmethod
    def scenario_from_dictionary(data: dict) -> HospitalScenario:
        """Sestaví instanci HospitalScenario ze slovníku načteného z JSON."""
        if type(data) is not dict:
            raise ValueError("Kořen JSON scénáře musí být objekt (slovník).")
        for required_key in ("hospital_name", "total_days", "doctors"):
            if required_key not in data:
                raise ValueError(f"Ve scénáři chybí povinná položka '{required_key}'.")

        scenario = HospitalScenario(
            hospital_name=data["hospital_name"],
            total_days=data["total_days"],
            doctors=[Doctor.from_dictionary(entry) for entry in data["doctors"]],
            start_weekday=data.get("start_weekday", 0),
            weekday_day_doctors=data.get("weekday_day_doctors", 1),
            weekend_day_doctors=data.get("weekend_day_doctors", 1),
            weekday_night_doctors=data.get("weekday_night_doctors", 1),
            weekend_night_doctors=data.get("weekend_night_doctors", 1),
            day_qualifications=data.get("day_qualifications", {}),
            night_qualifications=data.get("night_qualifications", {}),
            slot_overrides=data.get("slot_overrides", []),
            rules=RuleFactory.create_rules_list(data.get("rules", [])),
        )
        ConfigLoader._validate_rule_doctor_references(scenario)
        return scenario

    @staticmethod
    def _validate_rule_doctor_references(scenario: HospitalScenario):
        """Ověří, že všechna jména lékařů použitá v pravidlech existují ve scénáři."""
        for rule in scenario.rules:
            rule_dictionary = rule.to_dictionary()
            for key in ("doctor_name", "primary_doctor"):
                if rule_dictionary.get(key) is not None:
                    scenario.get_doctor_index(rule_dictionary[key])
            for related_name in rule_dictionary.get("related_doctors", []):
                scenario.get_doctor_index(related_name)

    @staticmethod
    def scenario_to_dictionary(scenario: HospitalScenario) -> dict:
        """Převede instanci HospitalScenario na slovník vhodný pro uložení do JSON."""
        return {
            "hospital_name": scenario.hospital_name,
            "total_days": scenario.total_days,
            "start_weekday": scenario.start_weekday,
            "weekday_day_doctors": scenario.weekday_day_doctors,
            "weekend_day_doctors": scenario.weekend_day_doctors,
            "weekday_night_doctors": scenario.weekday_night_doctors,
            "weekend_night_doctors": scenario.weekend_night_doctors,
            "day_qualifications": scenario.day_qualifications,
            "night_qualifications": scenario.night_qualifications,
            "slot_overrides": scenario.slot_overrides,
            "doctors": [doctor.to_dictionary() for doctor in scenario.doctors],
            "rules": [rule.to_dictionary() for rule in scenario.rules],
        }

    @staticmethod
    def load_app_settings(file_path: str) -> dict:
        """Načte běhová nastavení aplikace z JSON souboru nebo vrátí bezpečné výchozí hodnoty."""
        defaults = {
            "worker_count": max(1, min(4, os.cpu_count() or 2)),
            "mode": MODE_UNLIMITED,
            "limit_count": 10,
            "timeout_seconds": 15.0,
            "max_stored_schedules": 100,
            "default_scenario": os.path.join("config", "vo1_simple.json"),
        }
        if not os.path.isfile(file_path):
            return defaults
        with open(file_path, "r", encoding="utf-8") as settings_file:
            loaded = json.load(settings_file)
        if type(loaded) is not dict:
            raise ValueError("Soubor nastavení aplikace musí obsahovat JSON objekt.")

        merged = dict(defaults)
        for key in defaults:
            if key in loaded:
                merged[key] = loaded[key]
        if type(merged["worker_count"]) is not int or merged["worker_count"] < 1:
            raise ValueError("worker_count v nastavení musí být celé číslo alespoň 1.")
        merged["mode"] = str(merged["mode"]).strip().upper()
        if merged["mode"] not in ALLOWED_EXECUTION_MODES:
            raise ValueError(f"Nepovolený režim v nastavení: {merged['mode']}.")
        return merged

    @staticmethod
    def save_app_settings(settings: dict, file_path: str):
        """Uloží běhová nastavení aplikace do JSON souboru."""
        ensure_directory(os.path.dirname(os.path.abspath(file_path)))
        with open(file_path, "w", encoding="utf-8") as settings_file:
            json.dump(settings, settings_file, indent=2, ensure_ascii=False)
            settings_file.flush()

    @staticmethod
    def list_scenario_files(config_directory: str = "config") -> list:
        """Vrátí seřazený seznam JSON souborů scénářů ve složce config."""
        if not os.path.isdir(config_directory):
            return []
        return [
            os.path.join(config_directory, entry_name)
            for entry_name in sorted(os.listdir(config_directory))
            if entry_name.lower().endswith(".json") and entry_name.lower() != "app_settings.json"
        ]

"""Modul pro načítání a ukládání scénářů nemocnic i nastavení aplikace ve formátu JSON."""

import json
import os

from src.engine.worker_process import ALLOWED_EXECUTION_MODES, MODE_UNLIMITED
from src.model.doctor import Doctor
from src.model.hospital_scenario import HospitalScenario
from src.rules.rule_factory import RuleFactory


class ConfigLoader:
    """Načítá a ukládá scénáře nemocnic a běhovou konfiguraci z JSON souborů s validací."""

    @staticmethod
    def load_scenario(file_path: str) -> HospitalScenario:
        """
        Načte a zvaliduje kompletní scénář nemocnice včetně pravidel z JSON souboru.

        :param file_path: Cesta k JSON souboru scénáře.
        :return: Plně sestavená instance HospitalScenario.
        """
        if not os.path.isfile(file_path):
            raise FileNotFoundError(f"Konfigurační soubor scénáře nebyl nalezen: {file_path}")

        with open(file_path, "r", encoding="utf-8") as config_file:
            raw_data = json.load(config_file)

        return ConfigLoader.scenario_from_dictionary(raw_data)

    @staticmethod
    def save_scenario(scenario: HospitalScenario, file_path: str):
        """
        Uloží scénář nemocnice včetně lékařů, kapacit směn a pravidel do čitelného JSON souboru.

        :param scenario: Instance HospitalScenario k uložení.
        :param file_path: Cílová cesta JSON souboru.
        """
        parent_directory = os.path.dirname(os.path.abspath(file_path))
        ConfigLoader._ensure_directory(parent_directory)

        payload = ConfigLoader.scenario_to_dictionary(scenario)
        with open(file_path, "w", encoding="utf-8") as config_file:
            json.dump(payload, config_file, indent=2, ensure_ascii=False)
            config_file.flush()

    @staticmethod
    def scenario_from_dictionary(data: dict) -> HospitalScenario:
        """
        Sestaví instanci HospitalScenario ze zvalidovaného konfiguračního slovníku.

        :param data: Slovník načtený z JSON konfigurace.
        :return: Instance HospitalScenario.
        """
        if type(data) is not dict:
            raise ValueError("Kořen JSON scénáře musí být objekt (slovník).")
        for required_key in ("hospital_name", "total_days", "doctors"):
            if required_key not in data:
                raise ValueError(f"Ve scénáři chybí povinná položka '{required_key}'.")

        doctors = [Doctor.from_dictionary(entry) for entry in data["doctors"]]
        rules = RuleFactory.create_rules_list(data.get("rules", []))

        scenario = HospitalScenario(
            hospital_name=data["hospital_name"],
            total_days=data["total_days"],
            doctors=doctors,
            start_weekday=data.get("start_weekday", 0),
            weekday_day_doctors=data.get("weekday_day_doctors", 1),
            weekend_day_doctors=data.get("weekend_day_doctors", 1),
            weekday_night_doctors=data.get("weekday_night_doctors", 1),
            weekend_night_doctors=data.get("weekend_night_doctors", 1),
            day_qualifications=data.get("day_qualifications", {}),
            night_qualifications=data.get("night_qualifications", {}),
            slot_overrides=data.get("slot_overrides", []),
            rules=rules,
        )
        ConfigLoader._validate_rule_doctor_references(scenario)
        return scenario

    @staticmethod
    def _validate_rule_doctor_references(scenario: HospitalScenario):
        """
        Ověří, že všechna jména lékařů uvedená v pravidlech skutečně existují v seznamu lékařů.

        :param scenario: Sestavený scénář nemocnice.
        """
        for rule in scenario.rules:
            rule_dict = rule.to_dictionary()
            single_doctor = rule_dict.get("doctor_name")
            if single_doctor is not None:
                scenario.get_doctor_index(single_doctor)
            primary_doctor = rule_dict.get("primary_doctor")
            if primary_doctor is not None:
                scenario.get_doctor_index(primary_doctor)
            for related_name in rule_dict.get("related_doctors", []):
                scenario.get_doctor_index(related_name)

    @staticmethod
    def scenario_to_dictionary(scenario: HospitalScenario) -> dict:
        """
        Převede instanci HospitalScenario na slovník připravený k uložení do JSON.

        :param scenario: Instance HospitalScenario.
        :return: Slovník všech parametrů scénáře.
        """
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
        """
        Načte běhová nastavení aplikace z JSON souboru nebo vrátí bezpečné výchozí hodnoty.

        :param file_path: Cesta k souboru app_settings.json.
        :return: Slovník s nastavením počtu procesů, režimu, limitů a výchozího scénáře.
        """
        default_workers = max(1, min(4, os.cpu_count() or 2))
        defaults = {
            "worker_count": default_workers,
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
        if str(merged["mode"]).strip().upper() not in ALLOWED_EXECUTION_MODES:
            raise ValueError(f"Nepovolený režim v nastavení: {merged['mode']}.")
        merged["mode"] = str(merged["mode"]).strip().upper()
        return merged

    @staticmethod
    def save_app_settings(settings: dict, file_path: str):
        """
        Uloží běhová nastavení aplikace do JSON souboru.

        :param settings: Slovník s běhovým nastavením aplikace.
        :param file_path: Cílová cesta souboru.
        """
        parent_directory = os.path.dirname(os.path.abspath(file_path))
        ConfigLoader._ensure_directory(parent_directory)
        with open(file_path, "w", encoding="utf-8") as settings_file:
            json.dump(settings, settings_file, indent=2, ensure_ascii=False)
            settings_file.flush()

    @staticmethod
    def list_scenario_files(config_directory: str = "config") -> list:
        """
        Vrátí seřazený seznam JSON souborů se scénáři ve složce config (mimo app_settings.json).

        :param config_directory: Cesta ke konfigurační složce.
        :return: Seznam cest k nalezeným JSON scénářům.
        """
        if not os.path.isdir(config_directory):
            return []
        scenario_paths = []
        for entry_name in sorted(os.listdir(config_directory)):
            if entry_name.lower().endswith(".json") and entry_name.lower() != "app_settings.json":
                scenario_paths.append(os.path.join(config_directory, entry_name))
        return scenario_paths

    @staticmethod
    def _ensure_directory(directory_path: str):
        """
        Zajistí existenci cílové složky vytvořením přes os.mkdir.

        :param directory_path: Cesta ke složce.
        """
        if len(directory_path) == 0 or os.path.isdir(directory_path):
            return
        parent = os.path.dirname(directory_path)
        if len(parent) > 0 and parent != directory_path and not os.path.isdir(parent):
            ConfigLoader._ensure_directory(parent)
        if not os.path.isdir(directory_path):
            os.mkdir(directory_path)

"""Modul pro export nalezených rozpisů služeb do formátů TXT, CSV a JSON."""

import csv
import json
import os

from src.model.hospital_scenario import HospitalScenario
from src.storage.activity_logger import ensure_directory


class ScheduleExporter:
    """Exportuje nalezené rozpisy směn do čitelných souborů pro lékaře a vedení nemocnice."""

    @staticmethod
    def export_text(schedules: list, scenario: HospitalScenario, file_path: str):
        """Uloží přehledné kalendářní tabulky rozpisů včetně statistik lékařů do TXT."""
        ensure_directory(os.path.dirname(os.path.abspath(file_path)))
        blocks = [
            f"*** ROZPIS Č. {index + 1} z {len(schedules)} ***\n{schedules[index].format_for_doctors(scenario)}"
            for index in range(len(schedules))
        ]
        with open(file_path, "w", encoding="utf-8") as text_file:
            text_file.write("\n\n".join(blocks) + "\n")
            text_file.flush()

    @staticmethod
    def export_json(schedules: list, scenario: HospitalScenario, file_path: str):
        """Uloží nalezené rozpisy směn do strukturovaného JSON souboru."""
        ensure_directory(os.path.dirname(os.path.abspath(file_path)))
        payload = {
            "hospital_name": scenario.hospital_name,
            "exported_schedules_count": len(schedules),
            "schedules": [schedule.to_dictionary(scenario) for schedule in schedules],
        }
        with open(file_path, "w", encoding="utf-8") as json_file:
            json.dump(payload, json_file, indent=2, ensure_ascii=False)
            json_file.flush()

    @staticmethod
    def export_csv(schedules: list, scenario: HospitalScenario, file_path: str):
        """Uloží nalezené rozpisy směn do tabulkového CSV souboru se středníkem pro Excel."""
        ensure_directory(os.path.dirname(os.path.abspath(file_path)))
        with open(file_path, "w", encoding="utf-8", newline="") as csv_file:
            writer = csv.writer(csv_file, delimiter=";")
            writer.writerow(["Rozpis_cislo", "Den_cislo", "Den_v_tydnu", "Denni_smena", "Nocni_smena"])
            for schedule_number in range(len(schedules)):
                for day_entry in schedules[schedule_number].to_dictionary(scenario)["days"]:
                    writer.writerow([
                        schedule_number + 1,
                        day_entry["day_number"],
                        day_entry["weekday"],
                        ", ".join(day_entry["day_shift"]),
                        ", ".join(day_entry["night_shift"]),
                    ])
            csv_file.flush()

"""Modul pro export nalezených rozpisů služeb do formátů TXT, CSV a JSON."""

import csv
import json
import os

from src.model.hospital_scenario import HospitalScenario


class ScheduleExporter:
    """Exportuje nalezené rozpisy směn do čitelných souborů pro lékaře a vedení nemocnice."""

    @staticmethod
    def export_text(schedules: list, scenario: HospitalScenario, file_path: str):
        """
        Uloží přehledné kalendářní tabulky rozpisů včetně statistik lékařů do TXT souboru.

        :param schedules: Seznam instancí Schedule k exportu.
        :param scenario: Scénář nemocnice.
        :param file_path: Cílová cesta TXT souboru.
        """
        ScheduleExporter._ensure_parent_directory(file_path)
        blocks = []
        for index in range(len(schedules)):
            header = f"*** ROZPIS Č. {index + 1} z {len(schedules)} ***"
            blocks.append(header + "\n" + schedules[index].format_for_doctors(scenario))
        content = "\n\n".join(blocks) + "\n"
        with open(file_path, "w", encoding="utf-8") as text_file:
            text_file.write(content)
            text_file.flush()

    @staticmethod
    def export_json(schedules: list, scenario: HospitalScenario, file_path: str):
        """
        Uloží nalezené rozpisy směn do strukturovaného JSON souboru.

        :param schedules: Seznam instancí Schedule k exportu.
        :param scenario: Scénář nemocnice.
        :param file_path: Cílová cesta JSON souboru.
        """
        ScheduleExporter._ensure_parent_directory(file_path)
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
        """
        Uloží nalezené rozpisy směn do tabulkového CSV souboru (oddělovač středník pro Excel).

        :param schedules: Seznam instancí Schedule k exportu.
        :param scenario: Scénář nemocnice.
        :param file_path: Cílová cesta CSV souboru.
        """
        ScheduleExporter._ensure_parent_directory(file_path)
        with open(file_path, "w", encoding="utf-8", newline="") as csv_file:
            writer = csv.writer(csv_file, delimiter=";")
            writer.writerow(["Rozpis_cislo", "Den_cislo", "Den_v_tydnu", "Denni_smena", "Nocni_smena"])
            for schedule_number in range(len(schedules)):
                exported = schedules[schedule_number].to_dictionary(scenario)
                for day_entry in exported["days"]:
                    writer.writerow([
                        schedule_number + 1,
                        day_entry["day_number"],
                        day_entry["weekday"],
                        ", ".join(day_entry["day_shift"]),
                        ", ".join(day_entry["night_shift"]),
                    ])
            csv_file.flush()

    @staticmethod
    def _ensure_parent_directory(file_path: str):
        """
        Vytvoří nadřazenou složku cílového souboru pomocí os.mkdir, pokud ještě neexistuje.

        :param file_path: Cesta k ukládanému souboru.
        """
        directory_path = os.path.dirname(os.path.abspath(file_path))
        if len(directory_path) == 0 or os.path.isdir(directory_path):
            return
        parent = os.path.dirname(directory_path)
        if len(parent) > 0 and parent != directory_path and not os.path.isdir(parent):
            ScheduleExporter._ensure_parent_directory(parent)
        if not os.path.isdir(directory_path):
            os.mkdir(directory_path)

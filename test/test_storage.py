"""Unit testy souborového zámku, JSON konfigurace, exportů, čtečky vstupů, UI a main.py."""

import json
import os
import shutil
import unittest

from src.engine.parallel_coordinator import ParallelCoordinator
from src.engine.sequential_solver import SequentialSolver
from src.main import load_initial_scenario, parse_command_line_arguments, run_application
from src.model.schedule import Schedule
from src.storage.config_loader import ConfigLoader
from src.storage.instance_lock import InstanceLock
from src.storage.schedule_exporter import ScheduleExporter
from src.ui.console_controller import ConsoleController
from src.ui.input_reader import InputReader


class TestStorageAndUI(unittest.TestCase):
    """Ověřuje binární zámek, JSON konfigurace VO1-R5X, exporty, UI i spuštění přes main.py."""

    def setUp(self):
        """Vytvoří dočasný pracovní adresář pro testovací výstupy."""
        self.temporary_directory = os.path.join("output", "test_storage_temp")
        if os.path.isdir(self.temporary_directory):
            shutil.rmtree(self.temporary_directory)
        if not os.path.isdir("output"):
            os.mkdir("output")
        os.mkdir(self.temporary_directory)

    def tearDown(self):
        """Odstraní dočasný pracovní adresář."""
        if os.path.isdir(self.temporary_directory):
            shutil.rmtree(self.temporary_directory)

    def test_instance_lock_and_all_five_json_scenarios(self):
        """Ověří binární zámek lock.dat (0x00/0xFF) a vyřešení všech 5 JSON scénářů VO1 až R5X."""
        lock_path = os.path.join(self.temporary_directory, "test_lock.dat")
        first_lock = InstanceLock(lock_path)
        second_lock = InstanceLock(lock_path)
        self.assertTrue(first_lock.acquire())
        self.assertFalse(second_lock.acquire())
        first_lock.release()
        self.assertTrue(second_lock.acquire())
        recovery = InstanceLock(lock_path)
        self.assertFalse(recovery.acquire(force_unlock=False))
        self.assertTrue(recovery.acquire(force_unlock=True))
        recovery.release()

        for filename, limit_count, expected_count in (
            ("vo1_simple.json", None, 4),
            ("vt2_availability.json", 5, 5),
            ("vu3_qualifications.json", 10, 10),
            ("o4v_four_weeks.json", 1, 1),
            ("r5x_shortage.json", None, 0),
        ):
            scenario = ConfigLoader.load_scenario(os.path.join("config", filename))
            unused_schedules, found_count, unused_nodes = SequentialSolver(scenario).solve(limit_count=limit_count)
            self.assertEqual(found_count, expected_count)

    def test_json_roundtrip_and_schedule_exports(self):
        """Ověří uložení a načtení scénáře, nastavení i export rozpisů do TXT, CSV a JSON."""
        original = ConfigLoader.load_scenario(os.path.join("config", "vu3_qualifications.json"))
        saved_path = os.path.join(self.temporary_directory, "saved.json")
        ConfigLoader.save_scenario(original, saved_path)
        reloaded = ConfigLoader.load_scenario(saved_path)
        self.assertEqual(reloaded.hospital_name, original.hospital_name)
        self.assertEqual(len(reloaded.rules), len(original.rules))

        settings_path = os.path.join(self.temporary_directory, "settings.json")
        settings = ConfigLoader.load_app_settings(settings_path)
        settings["worker_count"] = 3
        ConfigLoader.save_app_settings(settings, settings_path)
        self.assertEqual(ConfigLoader.load_app_settings(settings_path)["worker_count"], 3)

        vo1 = ConfigLoader.load_scenario(os.path.join("config", "vo1_simple.json"))
        schedules, unused_count, unused_nodes = SequentialSolver(vo1).solve()
        txt_path = os.path.join(self.temporary_directory, "export.txt")
        csv_path = os.path.join(self.temporary_directory, "export.csv")
        json_path = os.path.join(self.temporary_directory, "export.json")
        ScheduleExporter.export_text(schedules, vo1, txt_path)
        ScheduleExporter.export_csv(schedules, vo1, csv_path)
        ScheduleExporter.export_json(schedules, vo1, json_path)
        with open(json_path, "r", encoding="utf-8") as exported_json:
            self.assertEqual(json.load(exported_json)["exported_schedules_count"], 4)
        self.assertTrue(os.path.isfile(txt_path) and os.path.isfile(csv_path) and isinstance(schedules[0], Schedule))

    def test_input_reader_validates_all_types_in_loop(self):
        """Ověří opakované načítání a validaci všech typů vstupů v InputReaderu."""
        entries = iter(["abc", "-5", "99", "4", "bad", "LIMIT", "ano", "", "Chirurgie", "abc", "-1", "3,5"])
        messages = []
        reader = InputReader(lambda unused_prompt: next(entries), lambda text: messages.append(text))
        self.assertEqual(reader.read_integer("Počet", 1, 10), 4)
        self.assertEqual(reader.read_choice("Režim", ("UNLIMITED", "LIMIT", "TIMEOUT")), "LIMIT")
        self.assertTrue(reader.read_yes_no("Potvrdit?", False))
        self.assertEqual(reader.read_non_empty_text("Název"), "Chirurgie")
        self.assertAlmostEqual(reader.read_positive_float("Timeout"), 3.5)
        self.assertGreaterEqual(len(messages), 6)

    def test_console_controller_live_reload_configure_export_and_logs(self):
        """Ověří průchod konzolovým UI: detail, uložení/znovunačtení JSON, výpočet, export, log i změnu režimu."""
        app_settings_file = os.path.join("config", "app_settings.json")
        with open(app_settings_file, "r", encoding="utf-8") as original_file:
            original_raw = original_file.read()
        saved_json = os.path.join("config", "test_ui_saved.json")
        exported_txt = os.path.join("output", "test_ui_export.txt")

        try:
            vo1_path = os.path.join("config", "vo1_simple.json")
            scenario = ConfigLoader.load_scenario(vo1_path)
            settings = ConfigLoader.load_app_settings(os.path.join(self.temporary_directory, "settings.json"))
            coordinator = ParallelCoordinator(log_directory=self.temporary_directory)
            outputs = []
            commands = iter([
                "2", "10",
                "9", "4", "test_ui_saved.json",
                "9", "1",
                "9", "3", saved_json,
                "1", "12",
                "7", "1", "a", "TXT", "test_ui_export",
                "11",
                "9", "2", "4",
                "8", "2", "UNLIMITED", "20",
                "1", "3",
                "8", "2", "LIMIT", "2", "20", "a",
                "12", "0",
            ])
            reader = InputReader(lambda unused_prompt: next(commands), lambda text: outputs.append(text))
            ConsoleController(coordinator, scenario, settings, reader, lambda text: outputs.append(text), vo1_path).run_interactive_loop()
            self.assertTrue(os.path.isfile(saved_json) and os.path.isfile(exported_txt))
            joined = "\n".join(outputs)
            self.assertIn("IDLE", joined)
            self.assertIn("Znovu načten", joined)
            self.assertIn("Exportováno", joined)
        finally:
            with open(app_settings_file, "w", encoding="utf-8") as restored_file:
                restored_file.write(original_raw)
            for cleanup_path in (saved_json, exported_txt):
                if os.path.isfile(cleanup_path):
                    os.remove(cleanup_path)

    def test_main_cli_locking_fallback_and_watch(self):
        """Ověří parsování sys.argv, záložní scénář, zámek instance a běh přes run_application."""
        self.assertEqual(parse_command_line_arguments(["--unlock", "--config", "a.json"]), (True, "a.json"))
        self.assertEqual(load_initial_scenario(os.path.join(self.temporary_directory, "missing.json")).hospital_name, "Výchozí oddělení")

        lock_file = os.path.join(self.temporary_directory, "main_lock.dat")
        blocker = InstanceLock(lock_file)
        self.assertTrue(blocker.acquire())
        self.assertEqual(run_application([], lock_file, output_function=lambda unused_text: None), 1)
        blocker.release()

        session = iter(["1", "12", "0"])
        outputs = []
        code = run_application(
            ["--unlock", "--config", os.path.join("config", "vo1_simple.json")],
            lock_file,
            lambda unused_prompt: next(session),
            lambda text: outputs.append(text),
        )
        self.assertEqual(code, 0)
        self.assertIn("dokončen", "\n".join(outputs))


if __name__ == "__main__":
    unittest.main()

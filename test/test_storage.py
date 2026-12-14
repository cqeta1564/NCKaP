"""Unit testy souborového zámku, JSON konfigurace, exportů, čtečky vstupů a konzolového UI."""

import json
import os
import shutil
import unittest

from src.engine.parallel_coordinator import ParallelCoordinator
from src.engine.sequential_solver import SequentialSolver
from src.main import parse_command_line_arguments
from src.model.schedule import Schedule
from src.storage.config_loader import ConfigLoader
from src.storage.instance_lock import InstanceLock
from src.storage.schedule_exporter import ScheduleExporter
from src.ui.console_controller import ConsoleController
from src.ui.input_reader import InputReader


class TestStorageAndUI(unittest.TestCase):
    """Ověřuje binární zámek, JSON konfigurace VO1-R5X, exporty i konzolové ovládání."""

    def setUp(self):
        """Vytvoří dočasný pracovní adresář pro testovací soubory."""
        self.temp_dir = os.path.join("output", "test_storage_temp")
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir)
        if not os.path.isdir("output"):
            os.mkdir("output")
        os.mkdir(self.temp_dir)

    def tearDown(self):
        """Uklidí dočasný pracovní adresář po dokončení testu."""
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_instance_lock_prevents_second_instance_and_supports_force_unlock(self):
        """Ověří binární zámek lock.dat (0x00 vs 0xFF) proti dvojímu spuštění a obnovu po pádu."""
        lock_path = os.path.join(self.temp_dir, "test_lock.dat")
        first_lock = InstanceLock(lock_path)
        second_lock = InstanceLock(lock_path)

        self.assertTrue(first_lock.acquire())
        self.assertFalse(second_lock.acquire())

        first_lock.release()
        self.assertTrue(second_lock.acquire())

        crashed_recovery_lock = InstanceLock(lock_path)
        self.assertFalse(crashed_recovery_lock.acquire(force_unlock=False))
        self.assertTrue(crashed_recovery_lock.acquire(force_unlock=True))
        crashed_recovery_lock.release()

    def test_all_five_bundled_json_scenarios_load_and_solve(self):
        """Ověří načtení všech 5 JSON scénářů ze složky config/ a jejich platné vyřešení."""
        expected_outcomes = [
            ("vo1_simple.json", None, 4),
            ("vt2_availability.json", 5, 5),
            ("vu3_qualifications.json", 10, 10),
            ("o4v_four_weeks.json", 1, 1),
            ("r5x_shortage.json", None, 0),
        ]
        for filename, limit_count, expected_count in expected_outcomes:
            path = os.path.join("config", filename)
            scenario = ConfigLoader.load_scenario(path)
            solver = SequentialSolver(scenario)
            unused_schedules, found_count, unused_nodes = solver.solve(limit_count=limit_count)
            self.assertEqual(found_count, expected_count)

    def test_scenario_and_settings_json_roundtrip(self):
        """Ověří uložení a opětovné načtení scénáře i nastavení aplikace."""
        original = ConfigLoader.load_scenario(os.path.join("config", "vu3_qualifications.json"))
        saved_path = os.path.join(self.temp_dir, "saved_scenario.json")
        ConfigLoader.save_scenario(original, saved_path)

        reloaded = ConfigLoader.load_scenario(saved_path)
        self.assertEqual(reloaded.hospital_name, original.hospital_name)
        self.assertEqual(len(reloaded.doctors), len(original.doctors))
        self.assertEqual(len(reloaded.rules), len(original.rules))

        settings_path = os.path.join(self.temp_dir, "settings.json")
        settings = ConfigLoader.load_app_settings(settings_path)
        settings["worker_count"] = 3
        ConfigLoader.save_app_settings(settings, settings_path)
        reloaded_settings = ConfigLoader.load_app_settings(settings_path)
        self.assertEqual(reloaded_settings["worker_count"], 3)

    def test_schedule_exporter_creates_txt_csv_and_json_files(self):
        """Ověří export nalezených rozpisů do souborů TXT, CSV a JSON."""
        scenario = ConfigLoader.load_scenario(os.path.join("config", "vo1_simple.json"))
        schedules, unused_count, unused_nodes = SequentialSolver(scenario).solve()

        txt_path = os.path.join(self.temp_dir, "export.txt")
        csv_path = os.path.join(self.temp_dir, "export.csv")
        json_path = os.path.join(self.temp_dir, "export.json")

        ScheduleExporter.export_text(schedules, scenario, txt_path)
        ScheduleExporter.export_csv(schedules, scenario, csv_path)
        ScheduleExporter.export_json(schedules, scenario, json_path)

        self.assertTrue(os.path.isfile(txt_path))
        self.assertTrue(os.path.isfile(csv_path))
        self.assertTrue(os.path.isfile(json_path))

        with open(json_path, "r", encoding="utf-8") as exported_json:
            parsed = json.load(exported_json)
        self.assertEqual(parsed["exported_schedules_count"], 4)
        self.assertIsInstance(schedules[0], Schedule)

    def test_input_reader_validates_invalid_entries_in_loop(self):
        """Ověří, že InputReader nezkolabuje na chybném vstupu a opakuje výzvu až do platné hodnoty."""
        simulated_inputs = iter(["abc", "-5", "99", "4", "neplatne", "LIMIT", "", "ano"])
        captured_outputs = []
        reader = InputReader(
            input_function=lambda unused_prompt: next(simulated_inputs),
            output_function=lambda message: captured_outputs.append(message),
        )
        number = reader.read_integer("Zadejte počet", 1, 10)
        mode = reader.read_choice("Režim", ("UNLIMITED", "LIMIT", "TIMEOUT"))
        empty_list = reader.read_comma_separated_strings("Položky")
        confirmed = reader.read_yes_no("Potvrdit?", False)

        self.assertEqual(number, 4)
        self.assertEqual(mode, "LIMIT")
        self.assertEqual(empty_list, [])
        self.assertTrue(confirmed)
        self.assertGreaterEqual(len(captured_outputs), 4)

    def test_console_controller_interactive_session_and_cli_parsing(self):
        """Ověří parsování sys.argv i průchod hlavním menu ConsoleController bez automatického startu."""
        unlock_flag, config_arg = parse_command_line_arguments(["--unlock", "--config", "config/vo1_simple.json"])
        self.assertTrue(unlock_flag)
        self.assertEqual(config_arg, "config/vo1_simple.json")

        scenario = ConfigLoader.load_scenario(os.path.join("config", "vo1_simple.json"))
        settings = ConfigLoader.load_app_settings(os.path.join(self.temp_dir, "default_settings.json"))
        coordinator = ParallelCoordinator(log_directory=self.temp_dir)

        commands = iter(["2", "10", "1", "0", "0"])
        printed_lines = []
        reader = InputReader(
            input_function=lambda unused_prompt: next(commands),
            output_function=lambda message: printed_lines.append(message),
        )
        controller = ConsoleController(
            coordinator=coordinator,
            initial_scenario=scenario,
            settings=settings,
            reader=reader,
            output_function=lambda message: printed_lines.append(message),
        )
        controller.run_interactive_loop()

        joined_output = "\n".join(printed_lines)
        self.assertIn("IDLE", joined_output)
        self.assertIn("VO1", joined_output)
        self.assertIn("korektně ukončena", joined_output)


if __name__ == "__main__":
    unittest.main()

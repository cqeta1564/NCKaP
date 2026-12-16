"""Hlavní vstupní bod aplikace pro fyzicky paralelní plánování směn lékařů v nemocnici."""

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.engine.parallel_coordinator import ParallelCoordinator
from src.model.doctor import Doctor
from src.model.hospital_scenario import HospitalScenario
from src.rules.rules import MaxOneShiftPerDayRule
from src.storage.config_loader import ConfigLoader
from src.storage.instance_lock import InstanceLock
from src.ui.console_controller import ConsoleController
from src.ui.input_reader import InputReader


def parse_command_line_arguments(arguments: list) -> tuple:
    """Zpracuje volitelné argumenty příkazové řádky (--unlock a --config <cesta>)."""
    force_unlock = False
    custom_scenario_path = None
    index = 0
    while index < len(arguments):
        token = arguments[index].strip()
        if token == "--unlock":
            force_unlock = True
        elif token == "--config" and index + 1 < len(arguments):
            custom_scenario_path = arguments[index + 1]
            index += 1
        index += 1
    return force_unlock, custom_scenario_path


def load_initial_scenario(scenario_path: str) -> HospitalScenario:
    """Načte počáteční scénář nemocnice z JSON nebo vrátí minimální záložní scénář."""
    if scenario_path is not None and os.path.isfile(scenario_path):
        return ConfigLoader.load_scenario(scenario_path)
    return HospitalScenario("Výchozí oddělení", 2, [Doctor("Adam"), Doctor("Barbora")], rules=[MaxOneShiftPerDayRule()])


def run_application(arguments=None, lock_file_path=None, input_function=input, output_function=print) -> int:
    """Zajistí zámek jediné instance, načte konfiguraci a spustí interaktivní konzoli."""
    os.chdir(PROJECT_ROOT)
    force_unlock, custom_scenario_path = parse_command_line_arguments(sys.argv[1:] if arguments is None else arguments)
    resolved_lock = lock_file_path if lock_file_path is not None else os.path.join(PROJECT_ROOT, "lock.dat")

    instance_lock = InstanceLock(resolved_lock)
    if not instance_lock.acquire(force_unlock=force_unlock):
        output_function("Chyba: Jiná instance aplikace již běží (lock.dat). Po pádu OS použijte --unlock.")
        return 1

    coordinator = ParallelCoordinator(log_directory=os.path.join(PROJECT_ROOT, "logs"))
    try:
        settings = ConfigLoader.load_app_settings(os.path.join(PROJECT_ROOT, "config", "app_settings.json"))
        scenario_path = custom_scenario_path if custom_scenario_path is not None else settings["default_scenario"]
        loaded_path = scenario_path if scenario_path is not None and os.path.isfile(scenario_path) else None
        reader = InputReader(input_function=input_function, output_function=output_function)
        ConsoleController(
            coordinator, load_initial_scenario(scenario_path), settings, reader, output_function, loaded_path
        ).run_interactive_loop()
        return 0
    finally:
        if coordinator.is_active():
            coordinator.stop()
        instance_lock.release()


def main():
    """Hlavní spouštěcí funkce předávající návratový kód operačnímu systému."""
    exit_code = run_application()
    if exit_code != 0:
        sys.exit(exit_code)


if __name__ == "__main__":
    main()

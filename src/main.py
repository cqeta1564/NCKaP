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
    """
    Zpracuje volitelné argumenty příkazové řádky (--unlock a --config <cesta>).

    :param arguments: Seznam argumentů sys.argv bez názvu skriptu.
    :return: Dvojice (force_unlock: bool, custom_scenario_path nebo None).
    """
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
    """
    Načte počáteční scénář nemocnice ze souboru nebo vytvoří minimální záložní scénář.

    :param scenario_path: Cesta k výchozímu JSON souboru scénáře.
    :return: Instance HospitalScenario.
    """
    if scenario_path is not None and os.path.isfile(scenario_path):
        return ConfigLoader.load_scenario(scenario_path)
    return HospitalScenario(
        hospital_name="Výchozí oddělení",
        total_days=2,
        doctors=[Doctor("Adam"), Doctor("Barbora")],
        rules=[MaxOneShiftPerDayRule()],
    )


def run_application(
    arguments=None,
    lock_file_path=None,
    input_function=input,
    output_function=print,
) -> int:
    """
    Zajistí zámek jediné instance, načte konfiguraci a spustí interaktivní konzolové rozhraní.

    :param arguments: Seznam argumentů příkazové řádky nebo None pro sys.argv[1:].
    :param lock_file_path: Vlastní cesta k binárnímu zámku nebo None pro výchozí lock.dat.
    :param input_function: Funkce pro načítání vstupu z klávesnice.
    :param output_function: Funkce pro výpis textu uživateli.
    :return: Návratový kód aplikace (0 při úspěchu, 1 při zablokování zámkem).
    """
    os.chdir(PROJECT_ROOT)
    cli_arguments = sys.argv[1:] if arguments is None else arguments
    force_unlock, custom_scenario_path = parse_command_line_arguments(cli_arguments)

    resolved_lock_path = (
        lock_file_path if lock_file_path is not None else os.path.join(PROJECT_ROOT, "lock.dat")
    )
    instance_lock = InstanceLock(resolved_lock_path)
    if not instance_lock.acquire(force_unlock=force_unlock):
        output_function("Chyba: Jiná instance aplikace již na tomto počítači běží (soubor lock.dat je uzamčen).")
        output_function(
            "Pokud předchozí běh skončil pádem operačního systému, spusťte program s přepínačem --unlock."
        )
        return 1

    coordinator = ParallelCoordinator(log_directory=os.path.join(PROJECT_ROOT, "logs"))
    try:
        settings_path = os.path.join(PROJECT_ROOT, "config", "app_settings.json")
        settings = ConfigLoader.load_app_settings(settings_path)
        target_scenario_path = (
            custom_scenario_path if custom_scenario_path is not None else settings["default_scenario"]
        )
        initial_scenario = load_initial_scenario(target_scenario_path)
        reader = InputReader(input_function=input_function, output_function=output_function)

        controller = ConsoleController(
            coordinator=coordinator,
            initial_scenario=initial_scenario,
            settings=settings,
            reader=reader,
            output_function=output_function,
        )
        controller.run_interactive_loop()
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

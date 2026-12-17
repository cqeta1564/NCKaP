"""Vstupní bod aplikace a jednoduché konzolové menu."""

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.model import Doctor, HospitalScenario
from src.parallel import ALLOWED_MODES, MODE_LIMIT, MODE_TIMEOUT, MODE_UNLIMITED, ParallelCoordinator
from src.rules import MaxOneShiftPerDayRule
from src.storage import InstanceLock, export_schedules_text, list_scenario_files, load_scenario

MENU_TEXT = (
    "[1] START  [2] STATUS  [3] PAUSE  [4] RESUME  [5] RESTART  [6] STOP\n"
    "[7] Výsledky a TXT export  [8] Režim a procesy  [9] Načíst/reload JSON  [10] LOG  [0] EXIT"
)


def read_integer(prompt: str, minimum: int, maximum: int, input_function=input, output_function=print) -> int:
    """Opakovaně načítá celé číslo v zadaném rozsahu bez pádu při chybném vstupu."""
    while True:
        raw = input_function(f"{prompt} ({minimum}..{maximum}): ").lstrip("\ufeff").strip()
        try:
            parsed = int(raw)
            if minimum <= parsed <= maximum:
                return parsed
        except ValueError:
            pass
        output_function(f"Chyba: Zadejte celé číslo od {minimum} do {maximum}.")


def read_choice(prompt: str, options: tuple, input_function=input, output_function=print) -> str:
    """Opakovaně načítá volbu z povolených možností."""
    hint = "/".join(options)
    while True:
        raw = input_function(f"{prompt} ({hint}): ").lstrip("\ufeff").strip().upper()
        if raw in options:
            return raw
        output_function(f"Chyba: Povolené možnosti jsou {hint}.")


def run_console_loop(coordinator: ParallelCoordinator, scenario: HospitalScenario,
                     scenario_path, input_function=input, output_function=print):
    """Hlavní smyčka menu; po startu čeká na uživatele a nespouští výpočet sama."""
    worker_count = max(1, min(4, os.cpu_count() or 2))
    mode = MODE_UNLIMITED
    limit_count = 10
    timeout_seconds = 15.0
    output_function("=== PLÁNOVÁNÍ SMĚN V NEMOCNICI (multiprocessing) ===")

    while True:
        status = coordinator.get_status()
        output_function(
            f"\nScénář: {scenario.hospital_name} | Procesy: {worker_count} | Režim: {mode}\n"
            f"Stav: {status['status']} | Nalezeno: {status['found']} | Čas: {status['elapsed']:.2f} s\n{MENU_TEXT}"
        )
        try:
            choice = read_integer("Volba", 0, 10, input_function, output_function)
        except (EOFError, KeyboardInterrupt):
            coordinator.stop()
            break

        if choice == 0:
            coordinator.stop()
            output_function("Aplikace byla čistě ukončena.")
            break
        if choice == 1:
            if coordinator.is_active():
                output_function("Výpočet již běží nebo je pozastaven.")
            else:
                coordinator.configure(scenario, worker_count, mode, limit_count, timeout_seconds)
                coordinator.start()
                current = coordinator.get_status()
                output_function(current["message"] if current["status"] == "INFEASIBLE" else "Výpočet zahájen.")
        elif choice == 2:
            output_function(f"Stav: {status['status']} | Čas: {status['elapsed']:.3f} s | Nalezeno: {status['found']} (uloženo: {status['stored']})")
            for worker in status["workers"]:
                output_function(f"  {worker['name']} | PID={worker['pid']} | {worker['state']:10s} | Nalezeno={worker['found']}")
        elif choice == 3:
            output_function("Pozastaveno." if coordinator.pause() else "Žádný výpočet neběží.")
        elif choice == 4:
            output_function("Obnoveno." if coordinator.resume() else "Výpočet není pozastaven.")
        elif choice == 5:
            coordinator.stop()
            coordinator.configure(scenario, worker_count, mode, limit_count, timeout_seconds)
            coordinator.start()
            output_function("Výpočet restartován.")
        elif choice == 6:
            output_function("Zastaveno." if coordinator.stop() else "Žádný výpočet neběží.")
        elif choice == 7:
            schedules = coordinator.get_collected_schedules()
            if len(schedules) == 0:
                output_function("Zatím nejsou uloženy žádné rozpisy.")
            else:
                target_scenario = coordinator.scenario if coordinator.scenario is not None else scenario
                count = read_integer("Kolik rozpisů vypsat", 0, len(schedules), input_function, output_function)
                for index in range(count):
                    output_function(f"\n--- Rozpis {index + 1} ---\n{schedules[index].format_for_doctors(target_scenario)}")
                if read_choice("Uložit do output/rozpis.txt?", ("A", "N"), input_function, output_function) == "A":
                    export_schedules_text(schedules, target_scenario, os.path.join("output", "rozpis.txt"))
                    output_function("Uloženo do output/rozpis.txt.")
        elif choice == 8:
            worker_count = read_integer("Počet procesů", 1, 32, input_function, output_function)
            mode = read_choice("Režim", ALLOWED_MODES, input_function, output_function)
            if mode == MODE_LIMIT:
                limit_count = read_integer("Limit řešení N", 1, 1000000, input_function, output_function)
            elif mode == MODE_TIMEOUT:
                timeout_seconds = float(read_integer("Timeout X (s)", 1, 3600, input_function, output_function))
            if coordinator.is_active() and read_choice("Restartovat výpočet?", ("A", "N"), input_function, output_function) == "A":
                coordinator.stop()
                coordinator.configure(scenario, worker_count, mode, limit_count, timeout_seconds)
                coordinator.start()
        elif choice == 9:
            files = list_scenario_files("config")
            output_function("[0] Znovu načíst aktuální JSON soubor")
            for index in range(len(files)):
                output_function(f"[{index + 1}] {files[index]}")
            picked = read_integer("Scénář", 0, len(files), input_function, output_function)
            try:
                chosen_path = scenario_path if picked == 0 else files[picked - 1]
                if chosen_path is not None:
                    scenario = load_scenario(chosen_path)
                    scenario_path = chosen_path
                    output_function(f"Načten scénář: {scenario.hospital_name}")
                    if coordinator.is_active() and read_choice("Restartovat výpočet?", ("A", "N"), input_function, output_function) == "A":
                        coordinator.stop()
                        coordinator.configure(scenario, worker_count, mode, limit_count, timeout_seconds)
                        coordinator.start()
            except (OSError, ValueError, KeyError) as error:
                output_function(f"Chyba JSON: {error}")
        elif choice == 10:
            if coordinator.activity_logger is None:
                output_function("Log ještě nebyl vytvořen.")
            else:
                for line in coordinator.activity_logger.read_recent_lines(20):
                    output_function("  " + line)


def run_application(arguments=None, lock_file_path=None, input_function=input, output_function=print) -> int:
    """Zamkne lock.dat, načte scénář a spustí konzolovou aplikaci."""
    os.chdir(PROJECT_ROOT)
    cli_arguments = sys.argv[1:] if arguments is None else arguments
    force_unlock = "--unlock" in cli_arguments
    scenario_path = os.path.join("config", "vo1_simple.json")
    if "--config" in cli_arguments and cli_arguments.index("--config") + 1 < len(cli_arguments):
        scenario_path = cli_arguments[cli_arguments.index("--config") + 1]

    instance_lock = InstanceLock(lock_file_path or os.path.join(PROJECT_ROOT, "lock.dat"))
    if not instance_lock.acquire(force_unlock=force_unlock):
        output_function("Chyba: Jiná instance již běží (lock.dat). Po pádu OS použijte --unlock.")
        return 1

    coordinator = ParallelCoordinator(os.path.join(PROJECT_ROOT, "logs"))
    try:
        if os.path.isfile(scenario_path):
            scenario = load_scenario(scenario_path)
            loaded_path = scenario_path
        else:
            scenario = HospitalScenario("Výchozí", 2, [Doctor("Adam"), Doctor("Barbora")], rules=[MaxOneShiftPerDayRule()])
            loaded_path = None
        run_console_loop(coordinator, scenario, loaded_path, input_function, output_function)
        return 0
    finally:
        coordinator.stop()
        instance_lock.release()


def main():
    """Hlavní funkce předávající návratový kód operačnímu systému."""
    exit_code = run_application()
    if exit_code != 0:
        sys.exit(exit_code)


if __name__ == "__main__":
    main()

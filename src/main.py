"""Vstupní bod programu a jednoduché konzolové menu."""

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.engine import InstanceLock, ParallelEngine
from src.model import Doctor, HospitalScenario, MaxOneShiftPerDayRule, format_schedule, load_scenario

MENU = (
    "[1] START  [2] STATUS  [3] PAUSE  [4] RESUME  [5] RESTART  [6] STOP\n"
    "[7] Výsledky / TXT  [8] Režim / procesy  [9] Načíst JSON  [10] LOG  [0] EXIT"
)


def read_number(prompt: str, minimum: int, maximum: int, input_function=input, output_function=print) -> int:
    """Opakovaně načítá celé číslo v zadaném rozsahu pomocí try/except."""
    while True:
        raw = input_function(f"{prompt} ({minimum}..{maximum}): ").lstrip("\ufeff").strip()
        try:
            parsed = int(raw)
            if minimum <= parsed <= maximum:
                return parsed
        except ValueError:
            pass
        output_function(f"Zadejte celé číslo od {minimum} do {maximum}.")


def run_menu(engine: ParallelEngine, scenario: HospitalScenario, scenario_path, input_function=input, output_function=print):
    """Hlavní interaktivní smyčka čekající na uživatele bez automatického startu."""
    worker_count = max(1, min(4, os.cpu_count() or 2))
    mode = "UNLIMITED"
    limit_count = 10
    timeout_seconds = 15.0

    while True:
        status = engine.get_status()
        output_function(f"\n{scenario.hospital_name} | {worker_count} proc. | {mode} | {status['status']} | Nalezeno: {status['found']} ({status['elapsed']:.2f} s)\n{MENU}")
        try:
            choice = read_number("Volba", 0, 10, input_function, output_function)
        except (EOFError, KeyboardInterrupt):
            engine.stop()
            break

        if choice == 0:
            engine.stop()
            output_function("Ukončeno.")
            break
        if choice == 1:
            if engine.start(scenario, worker_count, mode, limit_count, timeout_seconds):
                output_function(engine.message if engine.status == "INFEASIBLE" else "Výpočet zahájen.")
            else:
                output_function("Výpočet již běží.")
        elif choice == 2:
            output_function(f"Stav: {status['status']} | Čas: {status['elapsed']:.3f} s | Nalezeno: {status['found']} (uloženo: {status['stored']})")
            for worker_name, worker_pid, worker_state in status["workers"]:
                output_function(f"  {worker_name} | PID={worker_pid} | {worker_state}")
        elif choice == 3:
            output_function("Pozastaveno." if engine.pause() else "Nic neběží.")
        elif choice == 4:
            output_function("Obnoveno." if engine.resume() else "Není pozastaveno.")
        elif choice == 5:
            engine.stop()
            engine.start(scenario, worker_count, mode, limit_count, timeout_seconds)
            output_function("Restartováno.")
        elif choice == 6:
            output_function("Zastaveno." if engine.stop() else "Nic neběží.")
        elif choice == 7:
            if len(engine.schedules) == 0:
                output_function("Zatím žádné rozpisy.")
            else:
                target = engine.scenario if engine.scenario is not None else scenario
                count = read_number("Kolik vypsat", 0, len(engine.schedules), input_function, output_function)
                for index in range(count):
                    output_function(format_schedule(engine.schedules[index], target))
                if input_function("Uložit do output/rozpis.txt? (a/n): ").strip().lower() == "a":
                    if not os.path.isdir("output"):
                        os.mkdir("output")
                    with open(os.path.join("output", "rozpis.txt"), "w", encoding="utf-8") as output_file:
                        for schedule in engine.schedules:
                            output_file.write(format_schedule(schedule, target) + "\n\n")
                        output_file.flush()
                    output_function("Uloženo do output/rozpis.txt.")
        elif choice == 8:
            worker_count = read_number("Počet procesů", 1, 32, input_function, output_function)
            mode = ("UNLIMITED", "LIMIT", "TIMEOUT")[read_number("Režim [1=UNLIMITED, 2=LIMIT, 3=TIMEOUT]", 1, 3, input_function, output_function) - 1]
            if mode == "LIMIT":
                limit_count = read_number("Limit N", 1, 1000000, input_function, output_function)
            elif mode == "TIMEOUT":
                timeout_seconds = float(read_number("Timeout X (s)", 1, 3600, input_function, output_function))
        elif choice == 9:
            files = []
            for name in sorted(os.listdir("config")):
                if name.endswith(".json") and name != "app_settings.json":
                    files.append(os.path.join("config", name))
            output_function("[0] Znovu načíst aktuální JSON")
            for index in range(len(files)):
                output_function(f"[{index + 1}] {files[index]}")
            picked = read_number("Scénář", 0, len(files), input_function, output_function)
            try:
                chosen = scenario_path if picked == 0 else files[picked - 1]
                if chosen is not None:
                    scenario = load_scenario(chosen)
                    scenario_path = chosen
                    output_function(f"Načteno: {scenario.hospital_name}")
            except (OSError, ValueError, KeyError) as error:
                output_function(f"Chyba JSON: {error}")
        elif choice == 10:
            if engine.logger is None:
                output_function("Log ještě neexistuje.")
            else:
                for line in engine.logger.read_last(20):
                    output_function("  " + line)


def run_application(arguments=None, lock_file_path=None, input_function=input, output_function=print) -> int:
    """Zamkne lock.dat, načte scénář a spustí konzolové rozhraní."""
    os.chdir(PROJECT_ROOT)
    cli_arguments = sys.argv[1:] if arguments is None else arguments
    force_unlock = "--unlock" in cli_arguments
    scenario_path = os.path.join("config", "vo1_simple.json")
    if "--config" in cli_arguments and cli_arguments.index("--config") + 1 < len(cli_arguments):
        scenario_path = cli_arguments[cli_arguments.index("--config") + 1]

    lock = InstanceLock(lock_file_path or os.path.join(PROJECT_ROOT, "lock.dat"))
    if not lock.acquire(force_unlock=force_unlock):
        output_function("Chyba: Aplikace již běží (lock.dat). Po pádu OS použijte --unlock.")
        return 1

    engine = ParallelEngine(os.path.join(PROJECT_ROOT, "logs"))
    try:
        scenario = load_scenario(scenario_path) if os.path.isfile(scenario_path) else HospitalScenario("Výchozí", 2, [Doctor("Adam"), Doctor("Barbora")], rules=[MaxOneShiftPerDayRule()])
        run_menu(engine, scenario, scenario_path if os.path.isfile(scenario_path) else None, input_function, output_function)
        return 0
    finally:
        engine.stop()
        lock.release()


if __name__ == "__main__":
    exit_code = run_application()
    if exit_code != 0:
        sys.exit(exit_code)

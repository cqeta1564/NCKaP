"""Hlavní vstupní bod aplikace, validované načítání vstupů a interaktivní konzolové rozhraní."""

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.model import Doctor, HospitalScenario
from src.parallel import ALLOWED_MODES, MODE_LIMIT, MODE_TIMEOUT, ParallelCoordinator
from src.rules import MaxOneShiftPerDayRule
from src.storage import InstanceLock, export_schedules, list_scenario_files, load_app_settings, load_scenario

MENU_TEXT = (
    " [1] START  [2] STATUS  [3] PAUSE  [4] RESUME  [5] RESTART  [6] STOP\n"
    " [7] Výsledky a export (TXT/JSON)  [8] Nastavit režim a počet procesů\n"
    " [9] Načíst / znovu načíst JSON scénář  [10] Detail scénáře a LOG  [0] EXIT"
)


class InputReader:
    """Bezpečně načítá a validuje uživatelské vstupy v cyklu pomocí try/except."""

    def __init__(self, input_function=input, output_function=print):
        """Inicializuje čtečku vstupů s funkcemi pro čtení a výpis."""
        self._input = input_function
        self._output = output_function

    def _raw(self, prompt: str) -> str:
        """Načte řádek vstupu bez případného BOM znaku a okolních mezer."""
        return self._input(prompt).lstrip("\ufeff").strip()

    def read_text(self, prompt: str, default_value=None) -> str:
        """Opakovaně načítá neprázdný textový řetězec."""
        suffix = f" [{default_value}]: " if default_value is not None else ": "
        while True:
            value = self._raw(prompt + suffix)
            if len(value) == 0 and default_value is not None:
                return str(default_value)
            if len(value) > 0:
                return value
            self._output("Chyba: Hodnota nesmí být prázdná.")

    def read_integer(self, prompt: str, minimum: int, maximum: int, default_value=None) -> int:
        """Opakovaně načítá celé číslo v zadaném rozsahu."""
        suffix = f" [{default_value}]: " if default_value is not None else ": "
        while True:
            value = self._raw(prompt + suffix)
            if len(value) == 0 and default_value is not None:
                return int(default_value)
            try:
                parsed = int(value)
                if minimum <= parsed <= maximum:
                    return parsed
                self._output(f"Chyba: Zadejte číslo od {minimum} do {maximum}.")
            except ValueError:
                self._output("Chyba: Zadejte platné celé číslo.")

    def read_positive_float(self, prompt: str, default_value=None) -> float:
        """Opakovaně načítá kladné desetinné číslo."""
        suffix = f" [{default_value}]: " if default_value is not None else ": "
        while True:
            value = self._raw(prompt + suffix).replace(",", ".")
            if len(value) == 0 and default_value is not None:
                return float(default_value)
            try:
                parsed = float(value)
                if parsed > 0.0:
                    return parsed
                self._output("Chyba: Hodnota musí být větší než 0.")
            except ValueError:
                self._output("Chyba: Zadejte platné kladné číslo.")

    def read_choice(self, prompt: str, options: tuple, default_value=None) -> str:
        """Opakovaně načítá volbu z povolené n-tice hodnot."""
        hint = "/".join(options)
        default_hint = f" [{default_value}]" if default_value is not None else ""
        while True:
            value = self._raw(f"{prompt} ({hint}){default_hint}: ").upper()
            if len(value) == 0 and default_value is not None:
                return str(default_value).upper()
            if value in options:
                return value
            self._output(f"Chyba: Povolené možnosti: {hint}.")


class ConsoleApp:
    """Interaktivní konzolové rozhraní pro ovládání paralelního plánovače za běhu."""

    def __init__(self, coordinator: ParallelCoordinator, scenario: HospitalScenario,
                 settings: dict, reader: InputReader, output_function=print, scenario_path=None):
        """Inicializuje aplikaci s koordinátorem, načteným scénářem a nastavením."""
        self._coordinator = coordinator
        self._scenario = scenario
        self._scenario_path = scenario_path
        self._settings = dict(settings)
        self._reader = reader
        self._output = output_function

    def run(self):
        """Spustí hlavní interaktivní smyčku bez automatického startu výpočtu."""
        self._output("=== PLÁNOVÁNÍ SMĚN V NEMOCNICI (multiprocessing) ===")
        self._output("Připraveno. Výpočet se spouští až pokynem [1] START.")
        actions = {
            1: self._start, 2: self._status, 3: self._pause, 4: self._resume,
            5: self._restart, 6: self._stop, 7: self._results,
            8: self._configure, 9: self._load_json, 10: self._details_and_log,
        }
        while True:
            status = self._coordinator.get_status()
            self._output(
                f"\nScénář: {self._scenario.hospital_name} ({self._scenario.total_days} dnů, {len(self._scenario.doctors)} lékařů) "
                f"| Procesy: {self._settings['worker_count']} | Režim: {self._settings['mode']}\n"
                f"Stav: {status['status']} | Nalezeno: {status['found_count']} | Čas: {status['elapsed_seconds']:.2f} s\n{MENU_TEXT}"
            )
            try:
                choice = self._reader.read_integer("Volba", 0, 10)
            except (EOFError, KeyboardInterrupt):
                self._coordinator.stop()
                break
            if choice == 0:
                self._coordinator.stop()
                self._output("Aplikace byla čistě ukončena.")
                break
            actions[choice]()

    def _apply_config(self):
        """Přenese aktuální scénář a nastavení běhu do koordinátoru."""
        self._coordinator.configure(
            self._scenario, self._settings["worker_count"], self._settings["mode"],
            self._settings["limit_count"], self._settings["timeout_seconds"], self._settings["max_stored_schedules"],
        )

    def _restart_if_active(self):
        """Při změně parametrů během výpočtu nabídne okamžitý restart."""
        if self._coordinator.is_active() and self._reader.read_choice("Restartovat výpočet s novým nastavením?", ("A", "N"), "A") == "A":
            self._restart()

    def _start(self):
        """Zahájí paralelní výpočet na pozadí."""
        if self._coordinator.is_active():
            self._output("Výpočet již běží nebo je pozastaven.")
            return
        self._apply_config()
        self._coordinator.start()
        status = self._coordinator.get_status()
        self._output(status["feasibility_message"] if status["status"] == "INFEASIBLE" else "Paralelní výpočet zahájen.")

    def _status(self):
        """Vypíše souhrnný stav výpočtu i telemetrii jednotlivých procesů."""
        status = self._coordinator.get_status()
        self._output(
            f"\nStav: {status['status']} | Čas: {status['elapsed_seconds']:.3f} s | "
            f"Nalezeno: {status['found_count']} (uloženo: {status['stored_schedules_count']}) | "
            f"Úlohy: {status['completed_tasks']}/{status['total_tasks']} | Uzly: {status['total_visited_nodes']}"
        )
        for worker in status["workers"]:
            self._output(
                f"  {worker['worker_name']} | PID={worker['pid']} | {worker['state']:10s} | "
                f"Úloha={worker['current_task']} | Uzly={worker['visited_nodes']} | Nalezeno={worker['found_schedules']}"
            )

    def _pause(self):
        """Pozastaví výpočetní procesy."""
        self._output("Výpočet pozastaven." if self._coordinator.pause() else "Žádný výpočet neběží.")

    def _resume(self):
        """Obnoví pozastavený výpočet."""
        self._output("Výpočet obnoven." if self._coordinator.resume() else "Výpočet není pozastaven.")

    def _restart(self):
        """Zastaví stávající výpočet a spustí jej od začátku."""
        if self._coordinator.is_active():
            self._coordinator.stop()
        self._apply_config()
        self._coordinator.start()
        self._output("Výpočet restartován.")

    def _stop(self):
        """Zastaví probíhající výpočet bez ukončení aplikace."""
        self._output("Výpočet zastaven." if self._coordinator.stop() else "Žádný výpočet neběží.")

    def _results(self):
        """Zobrazí nalezené rozpisy pro lékaře a volitelně je uloží do souboru."""
        schedules = self._coordinator.get_collected_schedules()
        if len(schedules) == 0:
            self._output("Zatím nejsou k dispozici žádné uložené rozpisy.")
            return
        result_scenario = self._coordinator.scenario if self._coordinator.scenario is not None else self._scenario
        count = self._reader.read_integer(f"Kolik rozpisů vypsat (0..{len(schedules)})", 0, len(schedules), 1)
        for index in range(count):
            self._output(f"\n--- Rozpis {index + 1} ---\n{schedules[index].format_for_doctors(result_scenario)}")
        if self._reader.read_choice("Exportovat do output/?", ("A", "N"), "N") == "A":
            export_format = self._reader.read_choice("Formát", ("TXT", "JSON"), "TXT")
            file_name = self._reader.read_text("Název souboru bez přípony", "rozpis")
            path = os.path.join("output", f"{file_name}.{export_format.lower()}")
            export_schedules(schedules, result_scenario, path, export_format)
            self._output(f"Exportováno do: {path}")

    def _configure(self):
        """Nastaví počet procesů a režim výpočtu (UNLIMITED / LIMIT / TIMEOUT)."""
        self._settings["worker_count"] = self._reader.read_integer("Počet procesů", 1, 64, self._settings["worker_count"])
        mode = self._reader.read_choice("Režim", ALLOWED_MODES, self._settings["mode"])
        self._settings["mode"] = mode
        if mode == MODE_LIMIT:
            self._settings["limit_count"] = self._reader.read_integer("Limit řešení N", 1, 1000000, self._settings["limit_count"])
        elif mode == MODE_TIMEOUT:
            self._settings["timeout_seconds"] = self._reader.read_positive_float("Timeout X (s)", self._settings["timeout_seconds"])
        self._output("Nastavení aktualizováno.")
        self._restart_if_active()

    def _load_json(self):
        """Znovu načte aktuální JSON soubor nebo vybere jiný scénář z config/ či cesty."""
        self._output("[1] Znovu načíst aktuální JSON | [2] Vybrat z config/ | [3] Zadat vlastní cestu | [0] Zpět")
        action = self._reader.read_integer("Volba", 0, 3, 0)
        try:
            if action == 1 and self._scenario_path is not None:
                self._scenario = load_scenario(self._scenario_path)
            elif action == 2:
                files = list_scenario_files("config")
                for index in range(len(files)):
                    self._output(f"  [{index + 1}] {files[index]}")
                if len(files) == 0:
                    return
                self._scenario_path = files[self._reader.read_integer("Soubor", 1, len(files)) - 1]
                self._scenario = load_scenario(self._scenario_path)
            elif action == 3:
                self._scenario_path = self._reader.read_text("Cesta k JSON souboru")
                self._scenario = load_scenario(self._scenario_path)
            else:
                return
            self._output(f"Načten scénář: {self._scenario.hospital_name}")
            self._restart_if_active()
        except (OSError, ValueError, KeyError) as error:
            self._output(f"Chyba při načítání JSON: {error}")

    def _details_and_log(self):
        """Vypíše lékaře a pravidla scénáře i posledních 15 řádků crash-safe logu."""
        self._output(f"\n=== {self._scenario.hospital_name} ({self._scenario_path or 'výchozí'}) ===")
        self._output("Lékaři: " + ", ".join([str(doctor) for doctor in self._scenario.doctors]))
        for rule in self._scenario.rules:
            self._output("  - " + rule.describe())
        if self._coordinator.activity_logger is not None:
            self._output("--- Poslední záznamy logu ---")
            for line in self._coordinator.activity_logger.read_recent_lines(15):
                self._output("  " + line)


def parse_arguments(arguments: list) -> tuple:
    """Zpracuje přepínače příkazové řádky --unlock a --config <cesta>."""
    force_unlock = False
    scenario_path = None
    index = 0
    while index < len(arguments):
        if arguments[index] == "--unlock":
            force_unlock = True
        elif arguments[index] == "--config" and index + 1 < len(arguments):
            scenario_path = arguments[index + 1]
            index += 1
        index += 1
    return force_unlock, scenario_path


def run_application(arguments=None, lock_file_path=None, input_function=input, output_function=print) -> int:
    """Zamkne lock.dat, načte konfiguraci a spustí interaktivní aplikaci."""
    os.chdir(PROJECT_ROOT)
    force_unlock, custom_path = parse_arguments(sys.argv[1:] if arguments is None else arguments)
    instance_lock = InstanceLock(lock_file_path or os.path.join(PROJECT_ROOT, "lock.dat"))
    if not instance_lock.acquire(force_unlock=force_unlock):
        output_function("Chyba: Jiná instance již běží (lock.dat). Po pádu OS použijte --unlock.")
        return 1

    coordinator = ParallelCoordinator(os.path.join(PROJECT_ROOT, "logs"))
    try:
        settings = load_app_settings(os.path.join(PROJECT_ROOT, "config", "app_settings.json"))
        target_path = custom_path if custom_path is not None else settings["default_scenario"]
        if target_path is not None and os.path.isfile(target_path):
            scenario = load_scenario(target_path)
            loaded_path = target_path
        else:
            scenario = HospitalScenario("Výchozí oddělení", 2, [Doctor("Adam"), Doctor("Barbora")], rules=[MaxOneShiftPerDayRule()])
            loaded_path = None
        reader = InputReader(input_function, output_function)
        ConsoleApp(coordinator, scenario, settings, reader, output_function, loaded_path).run()
        return 0
    finally:
        coordinator.stop()
        instance_lock.release()


def main():
    """Spouštěcí funkce předávající návratový kód operačnímu systému."""
    exit_code = run_application()
    if exit_code != 0:
        sys.exit(exit_code)


if __name__ == "__main__":
    main()

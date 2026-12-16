"""Modul implementující interaktivní konzolové rozhraní pro konfiguraci i řízení výpočtu za běhu."""

import os

from src.engine.parallel_coordinator import ParallelCoordinator
from src.engine.sequential_solver import SequentialSolver
from src.engine.worker_process import ALLOWED_EXECUTION_MODES, MODE_LIMIT, MODE_TIMEOUT
from src.model.hospital_scenario import HospitalScenario
from src.model.shift_slot import WEEKDAY_NAMES
from src.storage.config_loader import ConfigLoader
from src.storage.schedule_exporter import ScheduleExporter
from src.ui.input_reader import InputReader

MAIN_MENU_TEXT = (
    " [1] START - zapnout paralelní generování | [2] STATUS - stav a pracovníci\n"
    " [3] PAUSE - pozastavit | [4] RESUME - obnovit | [5] RESTART | [6] STOP\n"
    " [7] Zobrazit a exportovat rozpisy (TXT/CSV/JSON) | [8] Režim a počet procesů\n"
    " [9] Načíst / znovu načíst / uložit JSON scénář | [10] Detail scénáře a pravidel\n"
    "[11] Crash-safe záznam činnosti (LOG) | [12] Sledovat živý průběh (Ctrl+C = menu)\n"
    " [0] EXIT - bezodkladně ukončit aplikaci i všechny procesy"
)


class ConsoleController:
    """Zprostředkovává interaktivní ovládání paralelního plánovače směn z konzole."""

    def __init__(self, coordinator: ParallelCoordinator, initial_scenario: HospitalScenario,
                 settings: dict, reader: InputReader = None, output_function=print, scenario_path=None):
        """Inicializuje řadič s koordinátorem, výchozím scénářem, nastavením a čtečkou vstupů."""
        self._coordinator = coordinator
        self._scenario = initial_scenario
        self._scenario_path = scenario_path
        self._settings = dict(settings)
        self._reader = reader if reader is not None else InputReader(output_function=output_function)
        self._output = output_function

    def run_interactive_loop(self):
        """Spustí hlavní interaktivní smyčku bez automatického startu výpočtu."""
        self._output("=== PLÁNOVÁNÍ SMĚN V NEMOCNICI (Fyzicky paralelní výpočet) ===")
        self._output("Aplikace je připravena. Výpočet se spouští až na Váš pokyn.")
        handlers = {
            1: self._handle_start,
            2: self._handle_status,
            3: self._handle_pause,
            4: self._handle_resume,
            5: self._handle_restart,
            6: self._handle_stop,
            7: self._handle_results,
            8: self._handle_configure,
            9: self._handle_json_files,
            10: self._print_scenario_details,
            11: self._handle_show_log,
            12: self._handle_watch,
        }
        while True:
            self._print_header()
            try:
                choice = self._reader.read_integer("Zvolte akci", 0, 12)
            except (EOFError, KeyboardInterrupt):
                self._output("\nPřerušeno z klávesnice. Ukončuji procesy...")
                self._coordinator.stop()
                break
            if choice == 0:
                if self._coordinator.is_active():
                    self._coordinator.stop()
                self._output("Aplikace byla korektně ukončena.")
                break
            handlers[choice]()

    def _format_mode(self) -> str:
        """Vrátí stručný popis aktuálního režimu vyhledávání."""
        if self._settings["mode"] == MODE_LIMIT:
            return f"LIMIT {self._settings['limit_count']}"
        if self._settings["mode"] == MODE_TIMEOUT:
            return f"TIMEOUT {self._settings['timeout_seconds']} s"
        return "BEZ OMEZENÍ"

    def _print_header(self):
        """Vypíše kompaktní stavový řádek a hlavní menu aplikace."""
        status = self._coordinator.get_status()
        self._output(
            f"\n-------------------------------------------------------------------\n"
            f"Scénář: {self._scenario.hospital_name} ({self._scenario.total_days} dnů, "
            f"{len(self._scenario.doctors)} lékařů, {len(self._scenario.rules)} pravidel) | "
            f"{self._settings['worker_count']} procesů | {self._format_mode()}\n"
            f"Stav: {status['status']} | Nalezeno: {status['found_count']} | Čas: {status['elapsed_seconds']:.2f} s\n"
            f"-------------------------------------------------------------------\n{MAIN_MENU_TEXT}"
        )

    def _apply_configuration(self):
        """Přenese aktuální scénář a nastavení běhu do koordinátoru."""
        self._coordinator.configure(
            self._scenario,
            self._settings["worker_count"],
            self._settings["mode"],
            self._settings["limit_count"],
            self._settings["timeout_seconds"],
            self._settings["max_stored_schedules"],
        )

    def _print_ethical_warnings(self):
        """Zobrazí případná upozornění na chybějící etická či bezpečnostní pravidla."""
        for warning_text in SequentialSolver(self._scenario).check_ethical_warnings():
            self._output("  [!] " + warning_text)

    def _offer_live_restart_if_active(self):
        """Nabídne okamžitý restart výpočtu při změně konfigurace za běhu."""
        if self._coordinator.is_active() and self._reader.read_yes_no(
            "Výpočet běží podle staré konfigurace. Restartovat jej nyní s novými požadavky?", True
        ):
            self._handle_restart()

    def _handle_start(self):
        """Zahájí paralelní generování na pozadí včetně výpisu etických varování."""
        if self._coordinator.is_active():
            self._output("Výpočet již běží nebo je pozastaven. Použijte STATUS, RESUME nebo RESTART.")
            return
        self._print_ethical_warnings()
        self._apply_configuration()
        self._coordinator.start()
        status = self._coordinator.get_status()
        if status["status"] == "INFEASIBLE":
            self._output(f"Scénář nemá žádné přípustné řešení: {status['feasibility_message']}")
        else:
            self._output("Paralelní generování bylo zahájeno na pozadí.")

    def _handle_status(self):
        """Vypíše podrobný stav výpočtu i telemetrii jednotlivých paralelních procesů."""
        status = self._coordinator.get_status()
        self._output(
            f"\n=== STAV VÝPOČTU ===\n"
            f"Stav: {status['status']} | Scénář: {status['hospital_name']} | Režim: {self._format_mode()}\n"
            f"Aktivní čas: {status['elapsed_seconds']:.3f} s | Nalezeno: {status['found_count']} "
            f"(uloženo: {status['stored_schedules_count']})\n"
            f"Úlohy: {status['completed_tasks']}/{status['total_tasks']} | Uzly celkem: {status['total_visited_nodes']}"
        )
        if len(status["feasibility_message"]) > 0:
            self._output(f"Proveditelnost: {status['feasibility_message']}")
        if status["log_file_path"] is not None:
            self._output(f"Log: {status['log_file_path']}")
        for worker in status["workers"]:
            task_label = str(worker["current_task"]) if worker["current_task"] >= 0 else "-"
            self._output(
                f"  {worker['worker_name']:9s} | PID: {worker['pid']:6d} | {worker['state']:10s} | "
                f"Úloha: {task_label:4s} | Uzly: {worker['visited_nodes']:9d} | Nalezeno: {worker['found_schedules']}"
            )

    def _handle_pause(self):
        """Pozastaví běžící výpočetní pracovníky."""
        self._output("Výpočet pozastaven." if self._coordinator.pause() else "Žádný výpočet neběží.")

    def _handle_resume(self):
        """Obnoví pozastavený výpočet."""
        self._output("Výpočet obnoven." if self._coordinator.resume() else "Výpočet není pozastaven.")

    def _handle_restart(self):
        """Ukončí stávající výpočet a spustí jej s aktuální konfigurací od začátku."""
        if self._coordinator.is_active():
            self._coordinator.stop()
        self._apply_configuration()
        self._coordinator.start()
        self._output("Výpočet byl restartován od začátku.")

    def _handle_stop(self):
        """Zastaví probíhající výpočet bez ukončení celé aplikace."""
        self._output("Výpočet čistě zastaven." if self._coordinator.stop() else "Žádný aktivní výpočet neběží.")

    def _handle_results(self):
        """Zobrazí nalezené rozpisy pro lékaře a nabídne jejich export do TXT, CSV nebo JSON."""
        schedules = self._coordinator.get_collected_schedules()
        status = self._coordinator.get_status()
        result_scenario = self._coordinator.scenario if self._coordinator.scenario is not None else self._scenario
        self._output(f"\nCelkem nalezeno: {status['found_count']} (v paměti uloženo: {len(schedules)}).")
        if len(schedules) == 0:
            return
        how_many = self._reader.read_integer(f"Kolik rozpisů vypsat (0..{len(schedules)})", 0, len(schedules), 1)
        for index in range(how_many):
            self._output(f"\n--- Rozpis č. {index + 1} ---\n{schedules[index].format_for_doctors(result_scenario)}")
        if self._reader.read_yes_no("Exportovat uložené rozpisy do složky output/?", False):
            export_format = self._reader.read_choice("Formát", ("TXT", "CSV", "JSON"), "TXT")
            base_name = self._reader.read_non_empty_text("Název souboru (bez přípony)", "rozpis_sluzeb")
            file_path = os.path.join("output", f"{base_name}.{export_format.lower()}")
            exporters = {"TXT": ScheduleExporter.export_text, "CSV": ScheduleExporter.export_csv, "JSON": ScheduleExporter.export_json}
            exporters[export_format](schedules, result_scenario, file_path)
            self._output(f"Exportováno do: {file_path}")

    def _handle_configure(self):
        """Nastaví počet procesů, režim běhu a paměťovou kapacitu i za běhu výpočtu."""
        self._settings["worker_count"] = self._reader.read_integer(
            f"Počet procesů (jádra: {os.cpu_count() or 4})", 1, 64, self._settings["worker_count"]
        )
        mode = self._reader.read_choice("Režim", ALLOWED_EXECUTION_MODES, self._settings["mode"])
        self._settings["mode"] = mode
        if mode == MODE_LIMIT:
            self._settings["limit_count"] = self._reader.read_integer("Limit řešení N", 1, 1000000, self._settings["limit_count"])
        elif mode == MODE_TIMEOUT:
            self._settings["timeout_seconds"] = self._reader.read_positive_float("Timeout X (s)", self._settings["timeout_seconds"])
        self._settings["max_stored_schedules"] = self._reader.read_integer(
            "Max. uložených rozpisů v paměti", 1, 10000, self._settings["max_stored_schedules"]
        )
        ConfigLoader.save_app_settings(self._settings, os.path.join("config", "app_settings.json"))
        self._output("Nastavení běhu uloženo.")
        self._offer_live_restart_if_active()

    def _handle_json_files(self):
        """Načte, znovu načte (po úpravě na disku) nebo uloží JSON scénář i za běhu."""
        self._output(
            "\n[1] Znovu načíst aktuální JSON soubor | [2] Vybrat ze složky config/\n"
            "[3] Načíst z vlastní cesty | [4] Uložit aktuální scénář do config/ | [0] Zpět"
        )
        selected_action = self._reader.read_integer("Volba", 0, 4, 0)
        try:
            if selected_action == 1:
                if self._scenario_path is None:
                    self._output("Aktuální scénář nebyl načten ze souboru.")
                    return
                self._scenario = ConfigLoader.load_scenario(self._scenario_path)
                self._output(f"Znovu načten scénář '{self._scenario.hospital_name}' z {self._scenario_path}.")
                self._offer_live_restart_if_active()
            elif selected_action == 2:
                files = ConfigLoader.list_scenario_files("config")
                for index in range(len(files)):
                    self._output(f"  [{index + 1}] {files[index]}")
                if len(files) > 0:
                    picked_path = files[self._reader.read_integer("Vyberte soubor", 1, len(files)) - 1]
                    self._scenario = ConfigLoader.load_scenario(picked_path)
                    self._scenario_path = picked_path
                    self._output(f"Načten scénář '{self._scenario.hospital_name}'.")
                    self._offer_live_restart_if_active()
            elif selected_action == 3:
                custom_path = self._reader.read_non_empty_text("Cesta k JSON souboru")
                self._scenario = ConfigLoader.load_scenario(custom_path)
                self._scenario_path = custom_path
                self._output(f"Načten scénář '{self._scenario.hospital_name}'.")
                self._offer_live_restart_if_active()
            elif selected_action == 4:
                file_name = self._reader.read_non_empty_text("Název souboru v config/")
                target_path = os.path.join("config", file_name if file_name.lower().endswith(".json") else file_name + ".json")
                ConfigLoader.save_scenario(self._scenario, target_path)
                self._scenario_path = target_path
                self._output(f"Scénář uložen do: {target_path}")
        except (OSError, ValueError, KeyError) as error:
            self._output(f"Chyba JSON konfigurace: {error}")

    def _print_scenario_details(self):
        """Vypíše parametry, lékaře, pravidla, denní výjimky a etická varování scénáře."""
        self._output(
            f"\n=== {self._scenario.hospital_name} ===\n"
            f"Soubor: {self._scenario_path or '(v paměti)'} | Dnů: {self._scenario.total_days} | "
            f"Start: {WEEKDAY_NAMES[self._scenario.start_weekday]}\n"
            f"Kapacity (vš/vík): D={self._scenario.weekday_day_doctors}/{self._scenario.weekend_day_doctors}, "
            f"N={self._scenario.weekday_night_doctors}/{self._scenario.weekend_night_doctors}\n"
            f"Atestace: denní={self._scenario.day_qualifications}, noční={self._scenario.night_qualifications}"
        )
        for index in range(len(self._scenario.doctors)):
            doctor = self._scenario.doctors[index]
            self._output(f"  Lékař [{index + 1}]: {doctor} (preference: {doctor.preferred_shift_type})")
        for index in range(len(self._scenario.rules)):
            self._output(f"  Pravidlo [{index + 1}]: {self._scenario.rules[index].describe()}")
        if len(self._scenario.slot_overrides) > 0:
            self._output(f"  Mimořádné přepisy: {self._scenario.slot_overrides}")
        self._print_ethical_warnings()

    def _handle_show_log(self):
        """Vypíše posledních 25 záznamů z crash-safe souboru logu činnosti."""
        logger = self._coordinator.activity_logger
        log_path = logger.log_file_path if logger is not None else None
        if log_path is None and os.path.isdir("logs"):
            log_files = [os.path.join("logs", name) for name in sorted(os.listdir("logs")) if name.lower().endswith(".log")]
            log_path = log_files[-1] if len(log_files) > 0 else None
        if log_path is None or not os.path.isfile(log_path):
            self._output("Dosud nebyl vytvořen žádný logovací soubor.")
            return
        self._output(f"\n--- Poslední záznamy logu: {log_path} ---")
        with open(log_path, "r", encoding="utf-8") as log_file:
            lines = [line.rstrip("\r\n") for line in log_file]
        for line in lines[-25:]:
            self._output("  " + line)

    def _handle_watch(self):
        """Průběžně vypisuje postup běžícího výpočtu až do dokončení nebo stisku Ctrl+C."""
        if not self._coordinator.is_active():
            self._handle_status()
            return
        self._output("Sleduji průběh výpočtu (Ctrl+C = návrat do menu bez zastavení)...")
        try:
            while not self._coordinator.wait_until_finished(timeout=0.5):
                snapshot = self._coordinator.get_status()
                self._output(
                    f"  [{snapshot['elapsed_seconds']:6.2f} s] {snapshot['status']} | "
                    f"Úlohy: {snapshot['completed_tasks']}/{snapshot['total_tasks']} | "
                    f"Uzly: {snapshot['total_visited_nodes']} | Nalezeno: {snapshot['found_count']}"
                )
                if snapshot["status"] == "PAUSED":
                    return
        except KeyboardInterrupt:
            self._output("\nSledování přerušeno, výpočet pokračuje na pozadí.")
            return
        self._output("Výpočet byl dokončen.")
        self._handle_status()

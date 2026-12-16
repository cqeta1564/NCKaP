"""Modul implementující interaktivní konzolové rozhraní pro konfiguraci i řízení výpočtu za běhu."""

import os

from src.engine.parallel_coordinator import ParallelCoordinator
from src.engine.sequential_solver import SequentialSolver
from src.engine.worker_process import (
    ALLOWED_EXECUTION_MODES,
    MODE_LIMIT,
    MODE_TIMEOUT,
    MODE_UNLIMITED,
)
from src.model.doctor import ALLOWED_SHIFT_PREFERENCES, Doctor, SHIFT_ANY, SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.model.shift_slot import WEEKDAY_NAMES
from src.rules.rules import (
    ALLOWED_CONSECUTIVE_MODES,
    ALLOWED_LIMIT_SCOPES,
    ALLOWED_PAIR_MODES,
    CONSECUTIVE_WORKING_DAYS,
    DoctorAvailabilityRule,
    DoctorPairRule,
    MaxConsecutiveRule,
    MaxOneShiftPerDayRule,
    RestAfterNightShiftRule,
    SCOPE_TOTAL,
    ShiftCountLimitRule,
)
from src.storage.config_loader import ConfigLoader
from src.storage.schedule_exporter import ScheduleExporter
from src.ui.input_reader import InputReader


class ConsoleController:
    """Zprostředkovává interaktivní ovládání paralelního plánovače směn z příkazové řádky."""

    def __init__(
        self,
        coordinator: ParallelCoordinator,
        initial_scenario: HospitalScenario,
        settings: dict,
        reader: InputReader = None,
        output_function=print,
    ):
        """
        Inicializuje konzolový řadič s koordinátorem, výchozím scénářem a nastavením.

        :param coordinator: Instance ParallelCoordinator řídící výpočetní procesy.
        :param initial_scenario: Výchozí načtený scénář nemocnice.
        :param settings: Slovník s běhovým nastavením (worker_count, mode, limit_count, timeout_seconds).
        :param reader: Volitelná instance InputReader pro čtení vstupů.
        :param output_function: Funkce pro výpis textu do konzole.
        """
        self._coordinator = coordinator
        self._scenario = initial_scenario
        self._settings = dict(settings)
        self._reader = reader if reader is not None else InputReader(output_function=output_function)
        self._output = output_function

    def run_interactive_loop(self):
        """Spustí hlavní interaktivní smyčku čekající na pokyny uživatele i během výpočtu."""
        self._output("===================================================================")
        self._output("   PLÁNOVÁNÍ SMĚN V NEMOCNICI (Fyzicky paralelní výpočetní systém) ")
        self._output("===================================================================")
        self._output("Aplikace je připravena. Výpočet se spouští až na Váš pokyn.")

        while True:
            self._print_main_menu()
            try:
                choice = self._reader.read_integer("Zvolte akci", 0, 12)
            except (EOFError, KeyboardInterrupt):
                self._output("\nZachycen požadavek na ukončení z klávesnice. Ukončuji procesy...")
                self._coordinator.stop()
                break

            if choice == 0:
                self._handle_exit()
                break
            self._dispatch_menu_choice(choice)

    def _print_main_menu(self):
        """Vypíše přehledné hlavní menu s aktuálně zvoleným scénářem a stavem enginu."""
        status = self._coordinator.get_status()
        mode_summary = self._format_mode_summary()
        self._output("\n-------------------------------------------------------------------")
        self._output(f"Aktivní scénář : {self._scenario.hospital_name} ({self._scenario.total_days} dnů, "
                     f"{len(self._scenario.doctors)} lékařů, {len(self._scenario.rules)} pravidel)")
        self._output(f"Nastavení běhu : {self._settings['worker_count']} procesů | Režim: {mode_summary}")
        self._output(f"Stav výpočtu   : {status['status']} | Nalezeno rozpisů: {status['found_count']} "
                     f"| Aktivní čas: {status['elapsed_seconds']:.2f} s")
        self._output("-------------------------------------------------------------------")
        self._output(" [1] Zapnout generování rozpisů (START)")
        self._output(" [2] Zobrazit aktuální probíhající stav a pracovníky (STATUS)")
        self._output(" [3] Pozastavit generování (PAUSE)")
        self._output(" [4] Obnovit pozastavený výpočet (RESUME)")
        self._output(" [5] Restartovat výpočet od začátku (RESTART)")
        self._output(" [6] Zastavit probíhající výpočet bez ukončení programu (STOP)")
        self._output(" [7] Prohlédnout a exportovat nalezené rozpisy pro lékaře")
        self._output(" [8] Nastavit režim výpočtu (BEZ OMEZENÍ / LIMIT / TIMEOUT) a počet procesů")
        self._output(" [9] Načíst nebo uložit scénář ze souboru JSON")
        self._output("[10] Interaktivní editor scénáře, lékařů a pravidel")
        self._output("[11] Zobrazit crash-safe záznam činnosti procesů a vláken (LOG)")
        self._output("[12] Sledovat živý průběh výpočtu až do dokončení (Ctrl+C = zpět do menu)")
        self._output(" [0] Bezodkladně ukončit aplikaci i všechny procesy (EXIT)")

    def _format_mode_summary(self) -> str:
        """
        Vrátí stručný popis aktuálně zvoleného režimu vyhledávání.

        :return: Textový popis režimu a jeho parametru.
        """
        mode = self._settings["mode"]
        if mode == MODE_LIMIT:
            return f"LIMIT {self._settings['limit_count']} řešení"
        if mode == MODE_TIMEOUT:
            return f"TIMEOUT {self._settings['timeout_seconds']} s"
        return "BEZ OMEZENÍ (všechna řešení)"

    def _dispatch_menu_choice(self, choice: int):
        """
        Zavolá obslužnou metodu odpovídající zvolené položce hlavního menu.

        :param choice: Číslo zvolené akce (1 až 12).
        """
        handlers = {
            1: self._handle_start,
            2: self._handle_status,
            3: self._handle_pause,
            4: self._handle_resume,
            5: self._handle_restart,
            6: self._handle_stop_calculation,
            7: self._handle_view_and_export_results,
            8: self._handle_configure_execution,
            9: self._handle_json_files_menu,
            10: self._handle_scenario_editor_menu,
            11: self._handle_show_activity_log,
            12: self._handle_watch_until_finished,
        }
        handlers[choice]()

    def _apply_configuration_to_coordinator(self):
        """Přenese aktuální scénář a nastavení běhu do instance ParallelCoordinator."""
        self._coordinator.configure(
            scenario=self._scenario,
            worker_count=self._settings["worker_count"],
            mode=self._settings["mode"],
            limit_count=self._settings["limit_count"],
            timeout_seconds=self._settings["timeout_seconds"],
            max_stored_schedules=self._settings["max_stored_schedules"],
        )

    def _handle_start(self):
        """Zahájí paralelní vyhledávání rozpisů na pozadí včetně výpisu etických upozornění."""
        if self._coordinator.is_active():
            self._output("Upozornění: Výpočet již běží nebo je pozastaven. Použijte STATUS, RESUME nebo RESTART.")
            return
        self._print_ethical_warnings()
        self._apply_configuration_to_coordinator()
        self._coordinator.start()
        immediate_status = self._coordinator.get_status()
        if immediate_status["status"] == "INFEASIBLE":
            self._output(f"Scénář nemá žádné přípustné řešení: {immediate_status['feasibility_message']}")
        else:
            self._output("Paralelní generování bylo zahájeno na pozadí. Aplikaci můžete plynule ovládat.")

    def _print_ethical_warnings(self):
        """Zobrazí případná upozornění na chybějící etická či bezpečnostní pravidla rozpisu."""
        warnings = SequentialSolver(self._scenario).check_ethical_warnings()
        for warning_text in warnings:
            self._output("  [!] " + warning_text)

    def _offer_live_restart_if_active(self):
        """Nabídne okamžitý přepočet, pokud uživatel upravil požadavky za běhu výpočtu."""
        if self._coordinator.is_active():
            if self._reader.read_yes_no(
                "Výpočet stále běží podle předchozích požadavků. Chcete jej nyní restartovat s novou konfigurací?",
                True,
            ):
                self._handle_restart()

    def _handle_status(self):
        """Vypíše podrobný stav výpočtu i telemetrii jednotlivých paralelních pracovníků."""
        status = self._coordinator.get_status()
        self._output("\n================ AKTUÁLNÍ STAV VÝPOČTU ================")
        self._output(f"Stav enginu            : {status['status']}")
        self._output(f"Nemocnice / scénář     : {status['hospital_name']}")
        self._output(f"Režim běhu             : {self._format_mode_summary()}")
        self._output(f"Aktivní čas výpočtu    : {status['elapsed_seconds']:.3f} s")
        self._output(f"Nalezeno rozpisů       : {status['found_count']} "
                     f"(uloženo k prohlížení: {status['stored_schedules_count']})")
        self._output(f"Prefixové úlohy        : {status['completed_tasks']} / {status['total_tasks']} dokončeno")
        self._output(f"Prohledané uzly celkem : {status['total_visited_nodes']}")
        if len(status["feasibility_message"]) > 0:
            self._output(f"Kontrola proveditelnosti: {status['feasibility_message']}")
        if status["log_file_path"] is not None:
            self._output(f"Aktivní soubor logu    : {status['log_file_path']}")

        if len(status["workers"]) > 0:
            self._output("--- Činnost jednotlivých výpočetních procesů ---")
            for worker in status["workers"]:
                task_label = str(worker["current_task"]) if worker["current_task"] >= 0 else "-"
                self._output(
                    f"  {worker['worker_name']:9s} | PID: {worker['pid']:6d} | Stav: {worker['state']:10s} "
                    f"| Úloha: {task_label:4s} | Uzly: {worker['visited_nodes']:9d} "
                    f"| Nalezeno: {worker['found_schedules']}"
                )

    def _handle_pause(self):
        """Pozastaví běžící výpočetní pracovníky."""
        if self._coordinator.pause():
            self._output("Výpočet byl pozastaven (procesy čekají bez zatěžování CPU až do pokynu RESUME).")
        else:
            self._output("Nelze pozastavit: žádný výpočet aktuálně neběží.")

    def _handle_resume(self):
        """Obnoví pozastavený výpočet."""
        if self._coordinator.resume():
            self._output("Výpočet byl úspěšně obnoven.")
        else:
            self._output("Nelze obnovit: výpočet není ve stavu PAUSED.")

    def _handle_restart(self):
        """Ukončí stávající výpočet a spustí jej s aktuální konfigurací znovu od začátku."""
        if self._coordinator.is_active():
            self._coordinator.stop()
        self._apply_configuration_to_coordinator()
        self._coordinator.start()
        self._output("Výpočet byl restartován od začátku.")

    def _handle_stop_calculation(self):
        """Zastaví probíhající výpočet bez ukončení celé aplikace."""
        if self._coordinator.stop():
            self._output("Výpočet byl čistě zastaven a všechny výpočetní procesy byly ukončeny.")
        else:
            self._output("Žádný aktivní výpočet momentálně neběží.")

    def _handle_exit(self):
        """Bezodkladně ukončí všechny výpočetní procesy a rozloučí se s uživatelem."""
        if self._coordinator.is_active():
            self._output("Ukončuji běžící výpočetní procesy a vlákna...")
            self._coordinator.stop()
        self._output("Aplikace byla korektně ukončena.")

    def _handle_view_and_export_results(self):
        """Umožní prohlížet nalezené rozpisy v konzoli a exportovat je do TXT, CSV nebo JSON."""
        schedules = self._coordinator.get_collected_schedules()
        status = self._coordinator.get_status()
        result_scenario = (
            self._coordinator.scenario if self._coordinator.scenario is not None else self._scenario
        )
        self._output(f"\nCelkem nalezeno přípustných rozpisů: {status['found_count']} "
                     f"(v paměti uloženo: {len(schedules)}).")
        if len(schedules) == 0:
            self._output("Zatím nejsou k dispozici žádné uložené rozpisy k zobrazení.")
            return

        how_many = self._reader.read_integer(
            f"Kolik rozpisů chcete vypsat na obrazovku (0..{len(schedules)})",
            0,
            len(schedules),
            min(1, len(schedules)),
        )
        for index in range(how_many):
            self._output(f"\n--- Rozpis č. {index + 1} ---")
            self._output(schedules[index].format_for_doctors(result_scenario))

        if self._reader.read_yes_no("Chcete uložené rozpisy exportovat do souboru ve složce output?", False):
            export_format = self._reader.read_choice("Formát exportu", ("TXT", "CSV", "JSON"), "TXT")
            base_name = self._reader.read_non_empty_text("Název výstupního souboru (bez přípony)", "rozpis_sluzeb")
            file_path = os.path.join("output", f"{base_name}.{export_format.lower()}")
            if export_format == "TXT":
                ScheduleExporter.export_text(schedules, result_scenario, file_path)
            elif export_format == "CSV":
                ScheduleExporter.export_csv(schedules, result_scenario, file_path)
            else:
                ScheduleExporter.export_json(schedules, result_scenario, file_path)
            self._output(f"Rozpisy byly úspěšně uloženy do souboru: {file_path}")

    def _handle_configure_execution(self):
        """Umožní změnit režim běhu (BEZ OMEZENÍ, LIMIT N, TIMEOUT X) a počet paralelních procesů i za běhu."""
        cpu_total = os.cpu_count() or 4
        self._settings["worker_count"] = self._reader.read_integer(
            f"Počet paralelních výpočetních procesů (dostupná logická jádra: {cpu_total})",
            1,
            64,
            self._settings["worker_count"],
        )
        selected_mode = self._reader.read_choice(
            "Režim výpočtu",
            ALLOWED_EXECUTION_MODES,
            self._settings["mode"],
        )
        self._settings["mode"] = selected_mode

        if selected_mode == MODE_LIMIT:
            self._settings["limit_count"] = self._reader.read_integer(
                "Hledaný počet přípustných řešení N",
                1,
                1000000,
                self._settings["limit_count"],
            )
        elif selected_mode == MODE_TIMEOUT:
            self._settings["timeout_seconds"] = self._reader.read_positive_float(
                "Časový limit vyhledávání X v sekundách",
                self._settings["timeout_seconds"],
            )

        self._settings["max_stored_schedules"] = self._reader.read_integer(
            "Maximální počet plných rozpisů uchovávaných v paměti",
            1,
            10000,
            self._settings["max_stored_schedules"],
        )
        ConfigLoader.save_app_settings(self._settings, os.path.join("config", "app_settings.json"))
        self._output("Nastavení běhu bylo aktualizováno a uloženo.")
        self._offer_live_restart_if_active()

    def _handle_json_files_menu(self):
        """Umožní načíst připravený scénář ze složky config nebo uložit aktuální scénář do JSON."""
        self._output("\n--- Práce s konfiguračními JSON soubory ---")
        self._output("[1] Načíst scénář ze složky config/")
        self._output("[2] Načíst scénář ze zadané vlastní cesty")
        self._output("[3] Uložit aktuální scénář do JSON souboru")
        self._output("[0] Zpět do hlavního menu")
        sub_choice = self._reader.read_integer("Volba", 0, 3, 0)

        try:
            if sub_choice == 1:
                files = ConfigLoader.list_scenario_files("config")
                if len(files) == 0:
                    self._output("Ve složce config/ nebyly nalezeny žádné JSON scénáře.")
                    return
                for index in range(len(files)):
                    self._output(f"  [{index + 1}] {files[index]}")
                picked = self._reader.read_integer("Vyberte číslo souboru", 1, len(files))
                self._scenario = ConfigLoader.load_scenario(files[picked - 1])
                self._output(f"Scénář '{self._scenario.hospital_name}' byl úspěšně načten.")
                self._offer_live_restart_if_active()
            elif sub_choice == 2:
                custom_path = self._reader.read_non_empty_text("Zadejte cestu k JSON souboru")
                self._scenario = ConfigLoader.load_scenario(custom_path)
                self._output(f"Scénář '{self._scenario.hospital_name}' byl úspěšně načten.")
                self._offer_live_restart_if_active()
            elif sub_choice == 3:
                file_name = self._reader.read_non_empty_text("Název souboru v config/ (např. vlastni.json)")
                if not file_name.lower().endswith(".json"):
                    file_name += ".json"
                target_path = os.path.join("config", file_name)
                ConfigLoader.save_scenario(self._scenario, target_path)
                self._output(f"Scénář byl uložen do: {target_path}")
        except (OSError, ValueError, KeyError) as error:
            self._output(f"Chyba při práci s JSON konfigurací: {error}")

    def _handle_scenario_editor_menu(self):
        """Interaktivní editor umožňující vytvořit či upravit nemocnici, lékaře a pravidla i během výpočtu."""
        modified = False
        while True:
            self._output("\n--- INTERAKTIVNÍ EDITOR SCÉNÁŘE ---")
            self._output("[1] Zobrazit kompletní detail aktuálního scénáře a pravidel")
            self._output("[2] Vytvořit zcela nový scénář nemocnice (krok za krokem)")
            self._output("[3] Přidat nového lékaře do aktuálního scénáře")
            self._output("[4] Změnit počet dnů a požadované počty lékařů / atestace na směnách")
            self._output("[5] Přidat nové pravidlo plánování")
            self._output("[6] Odebrat existující pravidlo plánování")
            self._output("[7] Upravit nebo odebrat existujícího lékaře")
            self._output("[8] Nastavit nebo zrušit mimořádnou kapacitu pro konkrétní den")
            self._output("[0] Návrat do hlavního menu")
            action = self._reader.read_integer("Zvolte operaci", 0, 8, 0)
            if action == 0:
                if modified:
                    self._offer_live_restart_if_active()
                return
            if action == 1:
                self._print_scenario_details()
            elif action == 2:
                self._wizard_create_new_scenario()
                modified = True
            elif action == 3:
                self._wizard_add_doctor()
                modified = True
            elif action == 4:
                self._wizard_update_horizon_and_capacities()
                modified = True
            elif action == 5:
                self._wizard_add_rule()
                modified = True
            elif action == 6:
                self._wizard_remove_rule()
                modified = True
            elif action == 7:
                self._wizard_edit_or_remove_doctor()
                modified = True
            elif action == 8:
                self._wizard_manage_slot_overrides()
                modified = True

    def _print_scenario_details(self):
        """Vypíše přehled všech parametrů, lékařů a aktivních pravidel aktuálního scénáře."""
        self._output(f"\n=== Scénář: {self._scenario.hospital_name} ===")
        self._output(
            f"Období: {self._scenario.total_days} dnů | První den: "
            f"{WEEKDAY_NAMES[self._scenario.start_weekday]}"
        )
        self._output(
            f"Kapacity směn: Všední denní={self._scenario.weekday_day_doctors}, "
            f"Víkend denní={self._scenario.weekend_day_doctors}, "
            f"Všední noční={self._scenario.weekday_night_doctors}, "
            f"Víkend noční={self._scenario.weekend_night_doctors}"
        )
        self._output(f"Požadované atestace (denní): {self._scenario.day_qualifications}")
        self._output(f"Požadované atestace (noční): {self._scenario.night_qualifications}")
        self._output("Lékaři:")
        doctors = self._scenario.doctors
        for index in range(len(doctors)):
            self._output(
                f"  [{index + 1}] {doctors[index]} (preference: {doctors[index].preferred_shift_type})"
            )
        self._output("Pravidla:")
        rules = self._scenario.rules
        if len(rules) == 0:
            self._output("  (žádná dodatečná pravidla)")
        for index in range(len(rules)):
            self._output(f"  [{index + 1}] {rules[index].describe()}")
        if len(self._scenario.slot_overrides) > 0:
            self._output(f"Mimořádné denní přepisy směn: {self._scenario.slot_overrides}")
        self._print_ethical_warnings()

    def _wizard_create_new_scenario(self):
        """Průvodce vytvořením nového scénáře nemocnice od nuly přímo v konzoli."""
        hospital_name = self._reader.read_non_empty_text("Název nemocnice / oddělení")
        total_days = self._reader.read_integer("Počet plánovaných dnů", 1, 365, 7)
        start_weekday = self._reader.read_integer("Počáteční den v týdnu (0=Po .. 6=Ne)", 0, 6, 0)
        doctors_total = self._reader.read_integer("Počet lékařů na oddělení", 1, 100, 2)

        doctors = []
        used_names = set()
        for number in range(doctors_total):
            while True:
                name = self._reader.read_non_empty_text(f"Jméno lékaře č. {number + 1}")
                if name in used_names:
                    self._output("Chyba: Lékař s tímto jménem již existuje.")
                    continue
                used_names.add(name)
                break
            qualifications = self._reader.read_comma_separated_strings(f"Atestace lékaře {name}")
            preference = self._reader.read_choice(
                f"Nezávazná preference směn pro {name}",
                ALLOWED_SHIFT_PREFERENCES,
                SHIFT_ANY,
            )
            doctors.append(Doctor(name, qualifications, preference))

        weekday_day = self._reader.read_integer("Počet lékařů na denní směně (všední den)", 0, doctors_total, 1)
        weekend_day = self._reader.read_integer("Počet lékařů na denní směně (víkend)", 0, doctors_total, weekday_day)
        weekday_night = self._reader.read_integer("Počet lékařů na noční směně (všední den)", 0, doctors_total, 1)
        weekend_night = self._reader.read_integer(
            "Počet lékařů na noční směně (víkend)", 0, doctors_total, weekday_night
        )
        day_qualifications = self._read_qualifications_map("denní směny", max(weekday_day, weekend_day))
        night_qualifications = self._read_qualifications_map("noční směny", max(weekday_night, weekend_night))

        rules = []
        if self._reader.read_yes_no("Přidat základní pravidlo 'max. 1 směna denně pro každého lékaře'?", True):
            rules.append(MaxOneShiftPerDayRule())

        self._scenario = HospitalScenario(
            hospital_name=hospital_name,
            total_days=total_days,
            doctors=doctors,
            start_weekday=start_weekday,
            weekday_day_doctors=weekday_day,
            weekend_day_doctors=weekend_day,
            weekday_night_doctors=weekday_night,
            weekend_night_doctors=weekend_night,
            day_qualifications=day_qualifications,
            night_qualifications=night_qualifications,
            rules=rules,
        )
        self._output("Nový scénář byl vytvořen. Nyní můžete přidat další pravidla (volba 5).")

    def _read_qualifications_map(self, label: str, max_doctors: int) -> dict:
        """
        Interaktivně načte slovník minimálních počtů atestací pro daný druh směny.

        :param label: Popis směny pro výzvu uživateli.
        :param max_doctors: Maximální počet lékařů na této směně.
        :return: Slovník {atestace: minimalni_pocet}.
        """
        qualifications_map = {}
        if max_doctors <= 0:
            return qualifications_map
        if not self._reader.read_yes_no(f"Vyžadují {label} konkrétní odbornou atestaci?", False):
            return qualifications_map
        while True:
            qualification_name = self._reader.read_optional_text(
                "Název požadované atestace (prázdný Enter ukončí zadávání)"
            )
            if len(qualification_name) == 0:
                break
            minimum_count = self._reader.read_integer(
                f"Minimální počet lékařů s atestací '{qualification_name}'",
                1,
                max_doctors,
                1,
            )
            qualifications_map[qualification_name.lower()] = minimum_count
        return qualifications_map

    def _wizard_add_doctor(self):
        """Přidá nového lékaře do aktuálního scénáře při zachování stávajících směn a pravidel."""
        existing_names = set([doctor.name for doctor in self._scenario.doctors])
        while True:
            name = self._reader.read_non_empty_text("Jméno nového lékaře")
            if name in existing_names:
                self._output("Chyba: Lékař s tímto jménem již ve scénáři je.")
                continue
            break
        qualifications = self._reader.read_comma_separated_strings(f"Atestace lékaře {name}")
        preference = self._reader.read_choice("Preference směny", ALLOWED_SHIFT_PREFERENCES, SHIFT_ANY)

        updated_doctors = self._scenario.doctors + [Doctor(name, qualifications, preference)]
        self._rebuild_scenario_with(doctors=updated_doctors)
        self._output(f"Lékař {name} byl přidán do scénáře.")

    def _wizard_update_horizon_and_capacities(self):
        """Upraví délku plánovaného období, počáteční den a kapacity či atestace směn."""
        maximum_doctors = len(self._scenario.doctors)
        total_days = self._reader.read_integer("Počet plánovaných dnů", 1, 365, self._scenario.total_days)
        start_weekday = self._reader.read_integer(
            "Počáteční den v týdnu (0=Po .. 6=Ne)", 0, 6, self._scenario.start_weekday
        )
        weekday_day = self._reader.read_integer(
            "Počet lékařů na denní směně (všední den)", 0, maximum_doctors, self._scenario.weekday_day_doctors
        )
        weekend_day = self._reader.read_integer(
            "Počet lékařů na denní směně (víkend)", 0, maximum_doctors, self._scenario.weekend_day_doctors
        )
        weekday_night = self._reader.read_integer(
            "Počet lékařů na noční směně (všední den)", 0, maximum_doctors, self._scenario.weekday_night_doctors
        )
        weekend_night = self._reader.read_integer(
            "Počet lékařů na noční směně (víkend)", 0, maximum_doctors, self._scenario.weekend_night_doctors
        )
        day_qualifications = self._read_qualifications_map("denní směny", max(weekday_day, weekend_day))
        night_qualifications = self._read_qualifications_map("noční směny", max(weekday_night, weekend_night))

        self._rebuild_scenario_with(
            total_days=total_days,
            start_weekday=start_weekday,
            weekday_day_doctors=weekday_day,
            weekend_day_doctors=weekend_day,
            weekday_night_doctors=weekday_night,
            weekend_night_doctors=weekend_night,
            day_qualifications=day_qualifications,
            night_qualifications=night_qualifications,
        )
        self._output("Kapacity a období scénáře byly aktualizovány.")

    def _rebuild_scenario_with(self, **overrides):
        """
        Znovu sestaví instanci HospitalScenario se změněnými parametry.

        :param overrides: Pojmenované parametry, které mají nahradit stávající hodnoty.
        """
        data = ConfigLoader.scenario_to_dictionary(self._scenario)
        doctors = overrides.pop("doctors", self._scenario.doctors)
        rules = overrides.pop("rules", self._scenario.rules)
        for key, value in overrides.items():
            data[key] = value

        self._scenario = HospitalScenario(
            hospital_name=data["hospital_name"],
            total_days=data["total_days"],
            doctors=doctors,
            start_weekday=data["start_weekday"],
            weekday_day_doctors=data["weekday_day_doctors"],
            weekend_day_doctors=data["weekend_day_doctors"],
            weekday_night_doctors=data["weekday_night_doctors"],
            weekend_night_doctors=data["weekend_night_doctors"],
            day_qualifications=data["day_qualifications"],
            night_qualifications=data["night_qualifications"],
            slot_overrides=data["slot_overrides"],
            rules=rules,
        )

    def _select_existing_doctor_name(self, allow_all: bool = False):
        """
        Umožní vybrat jméno lékaře ze seznamu lékařů aktuálního scénáře.

        :param allow_all: True, pokud volba 0 znamená 'všichni lékaři' (None).
        :return: Vybrané jméno lékaře nebo None.
        """
        doctors = self._scenario.doctors
        if allow_all:
            self._output("  [0] Všichni lékaři")
        for index in range(len(doctors)):
            self._output(f"  [{index + 1}] {doctors[index].name}")
        minimum_option = 0 if allow_all else 1
        picked = self._reader.read_integer("Vyberte lékaře", minimum_option, len(doctors))
        if picked == 0:
            return None
        return doctors[picked - 1].name

    def _wizard_add_rule(self):
        """Průvodce přidáním jednoho ze 6 typů pravidel do aktuálního scénáře."""
        self._output("\nVyberte typ nového pravidla:")
        self._output("  [1] Max. jedna směna za den (zákaz denní + noční v tentýž den)")
        self._output("  [2] Povinný odpočinek po noční směně (zákaz denní hned po noční)")
        self._output("  [3] Max. počet nočních směn / denních směn / pracovních dnů v řadě")
        self._output("  [4] Individuální dostupnost / dovolená / povolený typ směny lékaře")
        self._output("  [5] Minimální nebo maximální počet směn (za týden nebo celé období)")
        self._output("  [6] Vztah dvojice lékařů (zákaz společné směny nebo nutný školitel)")
        rule_choice = self._reader.read_integer("Typ pravidla", 1, 6)

        try:
            new_rule = self._build_rule_interactively(rule_choice)
            updated_rules = self._scenario.rules + [new_rule]
            self._scenario.set_rules(updated_rules)
            self._output(f"Pravidlo přidáno: {new_rule.describe()}")
        except ValueError as error:
            self._output(f"Pravidlo nebylo možné vytvořit: {error}")

    def _build_rule_interactively(self, rule_choice: int):
        """
        Načte parametry zvoleného pravidla od uživatele a vrátí jeho novou instanci.

        :param rule_choice: Číslo zvoleného typu pravidla (1 až 6).
        :return: Nová instance pravidla implementující SchedulingRuleInterface.
        """
        if rule_choice == 1:
            target = self._select_existing_doctor_name(allow_all=True)
            return MaxOneShiftPerDayRule(doctor_name=target)

        if rule_choice == 2:
            target = self._select_existing_doctor_name(allow_all=True)
            return RestAfterNightShiftRule(doctor_name=target)

        if rule_choice == 3:
            target = self._select_existing_doctor_name(allow_all=True)
            mode = self._reader.read_choice("Sledovaná řada", ALLOWED_CONSECUTIVE_MODES, CONSECUTIVE_WORKING_DAYS)
            limit = self._reader.read_integer("Maximální povolená délka řady za sebou", 1, 365, 3)
            return MaxConsecutiveRule(max_consecutive=limit, mode=mode, doctor_name=target)

        if rule_choice == 4:
            doctor_name = self._select_existing_doctor_name(allow_all=False)
            one_based_days = self._reader.read_integer_list(
                "Čísla konkrétních volných dnů (dovolená)", 1, self._scenario.total_days
            )
            forbidden_weekdays = self._reader.read_integer_list(
                "Zakázané dny v týdnu (0=Po, 1=Út, 2=St, 3=Čt, 4=Pá, 5=So, 6=Ne)", 0, 6
            )
            exception_one_based = []
            if len(forbidden_weekdays) > 0:
                exception_one_based = self._reader.read_integer_list(
                    "Výjimky ze zákazu dnů v týdnu (čísla dnů v období)", 1, self._scenario.total_days
                )
            allowed_shift = self._reader.read_choice("Povolený typ směny", ALLOWED_SHIFT_PREFERENCES, SHIFT_ANY)
            from_day = self._reader.read_integer("Platnost pravidla OD dne", 1, self._scenario.total_days, 1) - 1
            to_day = self._reader.read_integer(
                "Platnost pravidla DO dne", from_day + 1, self._scenario.total_days, self._scenario.total_days
            ) - 1
            return DoctorAvailabilityRule(
                doctor_name=doctor_name,
                forbidden_days=[day - 1 for day in one_based_days],
                forbidden_weekdays=forbidden_weekdays,
                exception_days=[day - 1 for day in exception_one_based],
                allowed_shift_type=allowed_shift,
                from_day=from_day,
                to_day=to_day,
            )

        if rule_choice == 5:
            target = self._select_existing_doctor_name(allow_all=True)
            scope = self._reader.read_choice("Časový rozsah", ALLOWED_LIMIT_SCOPES, SCOPE_TOTAL)
            shift_type = self._reader.read_choice("Typ počítaných směn", ALLOWED_SHIFT_PREFERENCES, SHIFT_ANY)
            min_shifts = self._reader.read_integer("Minimální počet směn", 0, 730, 0)
            has_max = self._reader.read_yes_no("Chcete omezit i maximální počet směn?", True)
            max_shifts = (
                self._reader.read_integer("Maximální počet směn", min_shifts, 730, max(min_shifts, 3))
                if has_max
                else None
            )
            return ShiftCountLimitRule(
                doctor_name=target,
                scope=scope,
                shift_type=shift_type,
                min_shifts=min_shifts,
                max_shifts=max_shifts,
            )

        primary = self._select_existing_doctor_name(allow_all=False)
        mode = self._reader.read_choice("Typ párového pravidla", ALLOWED_PAIR_MODES)
        related_names = []
        while len(related_names) == 0:
            self._output("Vyberte souvisejícího kolegu:")
            partner = self._select_existing_doctor_name(allow_all=False)
            if partner == primary:
                self._output("Chyba: Zvolte jiného lékaře než primárního.")
                continue
            if partner not in related_names:
                related_names.append(partner)
            if not self._reader.read_yes_no("Přidat ještě dalšího souvisejícího lékaře?", False):
                break
        weekdays = self._reader.read_integer_list(
            "Dny v týdnu platnosti (0=Po..6=Ne, prázdné = všechny dny)", 0, 6
        )
        active_weekdays = weekdays if len(weekdays) > 0 else None
        return DoctorPairRule(mode, primary, related_names, active_weekdays)

    def _wizard_remove_rule(self):
        """Umožní odebrat vybrané pravidlo ze seznamu pravidel aktuálního scénáře."""
        rules = self._scenario.rules
        if len(rules) == 0:
            self._output("Scénář aktuálně neobsahuje žádná pravidla k odebrání.")
            return
        for index in range(len(rules)):
            self._output(f"  [{index + 1}] {rules[index].describe()}")
        picked = self._reader.read_integer("Číslo pravidla k odebrání (0 = zrušit)", 0, len(rules), 0)
        if picked == 0:
            return
        removed = rules.pop(picked - 1)
        self._scenario.set_rules(rules)
        self._output(f"Odebráno pravidlo: {removed.describe()}")

    def _wizard_edit_or_remove_doctor(self):
        """Umožní změnit atestace či preferenci existujícího lékaře nebo jej ze scénáře odebrat."""
        doctors = self._scenario.doctors
        for index in range(len(doctors)):
            self._output(f"  [{index + 1}] {doctors[index]} (preference: {doctors[index].preferred_shift_type})")
        picked = self._reader.read_integer("Vyberte číslo lékaře (0 = zrušit)", 0, len(doctors), 0)
        if picked == 0:
            return
        selected_doctor = doctors[picked - 1]
        sub_action = self._reader.read_choice(
            f"Operace pro lékaře {selected_doctor.name}",
            ("UPRAVIT", "ODEBRAT"),
            "UPRAVIT",
        )
        if sub_action == "UPRAVIT":
            new_qualifications = self._reader.read_comma_separated_strings(
                f"Nové atestace pro {selected_doctor.name}"
            )
            new_preference = self._reader.read_choice(
                f"Nová preference směn pro {selected_doctor.name}",
                ALLOWED_SHIFT_PREFERENCES,
                selected_doctor.preferred_shift_type,
            )
            doctors[picked - 1] = Doctor(selected_doctor.name, new_qualifications, new_preference)
            self._rebuild_scenario_with(doctors=doctors)
            self._output(f"Údaje lékaře {selected_doctor.name} byly aktualizovány.")
            return

        if len(doctors) <= 1:
            self._output("Chyba: Ve scénáři musí zůstat alespoň jeden lékař.")
            return

        remaining_doctors = [doctor for doctor in doctors if doctor.name != selected_doctor.name]
        remaining_rules = [
            rule for rule in self._scenario.rules
            if not self._rule_references_doctor(rule, selected_doctor.name)
        ]
        try:
            self._rebuild_scenario_with(doctors=remaining_doctors, rules=remaining_rules)
            self._output(f"Lékař {selected_doctor.name} (včetně navázaných pravidel) byl odebrán.")
        except ValueError as error:
            self._output(f"Nelze odebrat lékaře kvůli kapacitě směn: {error}")

    @staticmethod
    def _rule_references_doctor(rule, doctor_name: str) -> bool:
        """
        Zjistí, zda pravidlo přímo odkazuje na zadané jméno lékaře.

        :param rule: Instance pravidla.
        :param doctor_name: Jméno kontrolovaného lékaře.
        :return: True, pokud pravidlo lékaře zmiňuje, jinak False.
        """
        definition = rule.to_dictionary()
        if definition.get("doctor_name") == doctor_name:
            return True
        if definition.get("primary_doctor") == doctor_name:
            return True
        if doctor_name in definition.get("related_doctors", []):
            return True
        return False

    def _wizard_manage_slot_overrides(self):
        """Umožní nastavit nebo vymazat mimořádný počet lékařů a atestace pro konkrétní den a směnu."""
        mode = self._reader.read_choice("Správa denních výjimek směn", ("PRIDAT", "VYMAZAT_VSE"), "PRIDAT")
        if mode == "VYMAZAT_VSE":
            self._rebuild_scenario_with(slot_overrides=[])
            self._output("Všechny mimořádné denní výjimky směn byly odstraněny.")
            return

        day_number = self._reader.read_integer("Číslo dne pro mimořádnou změnu", 1, self._scenario.total_days, 1)
        shift_type = self._reader.read_choice("Typ směny", (SHIFT_DAY, SHIFT_NIGHT), SHIFT_DAY)
        required_count = self._reader.read_integer(
            "Mimořádný požadovaný počet lékařů na této směně",
            0,
            len(self._scenario.doctors),
            1,
        )
        qualifications = self._read_qualifications_map("tuto mimořádnou směnu", required_count)

        existing = [
            item for item in self._scenario.slot_overrides
            if not (item["day_index"] == day_number - 1 and item["shift_type"] == shift_type)
        ]
        existing.append({
            "day_index": day_number - 1,
            "shift_type": shift_type,
            "required_doctors_count": required_count,
            "required_qualifications": qualifications,
        })
        self._rebuild_scenario_with(slot_overrides=existing)
        self._output(f"Mimořádná kapacita pro den {day_number} ({shift_type}) byla uložena.")

    def _handle_show_activity_log(self):
        """Vypíše poslední záznamy z crash-safe souboru logu činnosti vláken a procesů."""
        logger = self._coordinator.activity_logger
        if logger is None:
            log_files = self._find_existing_logs()
            if len(log_files) == 0:
                self._output("Dosud nebyl vytvořen žádný logovací soubor.")
                return
            latest_path = log_files[-1]
            self._print_log_file_tail(latest_path)
            return

        self._print_log_file_tail(logger.log_file_path)

    @staticmethod
    def _find_existing_logs() -> list:
        """
        Vyhledá existující soubory .log ve složce logs/.

        :return: Seřazený seznam cest k nalezeným logovacím souborům.
        """
        if not os.path.isdir("logs"):
            return []
        found = []
        for name in sorted(os.listdir("logs")):
            if name.lower().endswith(".log"):
                found.append(os.path.join("logs", name))
        return found

    def _print_log_file_tail(self, log_path: str):
        """
        Vypíše posledních 25 řádků zadaného logovacího souboru.

        :param log_path: Cesta k souboru logu.
        """
        self._output(f"\n--- Poslední záznamy z crash-safe logu: {log_path} ---")
        if not os.path.isfile(log_path):
            self._output("(Logovací soubor nebyl nalezen.)")
            return
        with open(log_path, "r", encoding="utf-8") as log_file:
            all_lines = [line.rstrip("\r\n") for line in log_file]
        tail_lines = all_lines[-25:] if len(all_lines) > 25 else all_lines
        for line in tail_lines:
            self._output("  " + line)

    def _handle_watch_until_finished(self):
        """Průběžně vypisuje postup běžícího výpočtu až do jeho dokončení nebo stisku Ctrl+C."""
        if not self._coordinator.is_active():
            self._output("Žádný aktivní výpočet momentálně neběží.")
            self._handle_status()
            return

        self._output("Sleduji průběh výpočtu (stiskem Ctrl+C se vrátíte do menu bez zastavení výpočtu)...")
        try:
            while not self._coordinator.wait_until_finished(timeout=0.5):
                snapshot = self._coordinator.get_status()
                self._output(
                    f"  [{snapshot['elapsed_seconds']:6.2f} s] Stav: {snapshot['status']} | "
                    f"Úlohy: {snapshot['completed_tasks']}/{snapshot['total_tasks']} | "
                    f"Uzly: {snapshot['total_visited_nodes']} | Nalezeno: {snapshot['found_count']}"
                )
                if snapshot["status"] == "PAUSED":
                    self._output("Výpočet je pozastaven. Vracím řízení do hlavního menu.")
                    return
        except KeyboardInterrupt:
            self._output("\nSledování přerušeno, výpočet pokračuje na pozadí.")
            return

        self._output("Výpočet byl dokončen.")
        self._handle_status()

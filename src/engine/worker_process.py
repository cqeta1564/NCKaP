"""Modul definující výpočetní proces WorkerProcess dědící z multiprocessing.Process."""

import multiprocessing
import os
from queue import Empty

from src.engine.sequential_solver import SequentialSolver
from src.model.hospital_scenario import HospitalScenario

MODE_UNLIMITED = "UNLIMITED"
MODE_LIMIT = "LIMIT"
MODE_TIMEOUT = "TIMEOUT"
ALLOWED_EXECUTION_MODES = (MODE_UNLIMITED, MODE_LIMIT, MODE_TIMEOUT)

WORKER_IDLE = 0
WORKER_WORKING = 1
WORKER_PAUSED = 2
WORKER_FINISHED = 3
WORKER_STATE_LABELS = {
    WORKER_IDLE: "ČEKÁ",
    WORKER_WORKING: "PRACUJE",
    WORKER_PAUSED: "POZASTAVEN",
    WORKER_FINISHED: "DOKONČEN",
}
TELEMETRY_FLUSH_INTERVAL = 256


class WorkerProcess(multiprocessing.Process):
    """Samostatný OS proces prohledávající přidělené disjunktní podstromy rozpisů směn."""

    def __init__(self, worker_index: int, scenario: HospitalScenario, start_slot_index: int,
                 execution_config: dict, shared_channels: dict, activity_logger=None):
        """Inicializuje výpočetní proces se sdílenými kanály a konfigurací běhu.

        :param worker_index: Pořadový index pracovníka (od 0).
        :param scenario: Řešený scénář nemocnice.
        :param start_slot_index: Index směny navazující za prefixem úlohy.
        :param execution_config: Slovník s klíči mode, limit_count a max_stored_schedules.
        :param shared_channels: Slovník sdílených front, událostí, Value a Array primitiv.
        :param activity_logger: Volitelný crash-safe logger činnosti.
        """
        super().__init__(name=f"Worker-{worker_index + 1}")
        self._worker_index = worker_index
        self._actor_label = f"Worker-{worker_index + 1}"
        self._scenario = scenario
        self._start_slot_index = start_slot_index
        self._mode = execution_config["mode"]
        self._limit_count = execution_config["limit_count"]
        self._max_stored_schedules = execution_config["max_stored_schedules"]
        self._shared_channels = shared_channels
        self._activity_logger = activity_logger
        self._storage_is_full = False
        self._pending_solutions = 0

    def _log(self, event_type: str, detail: str):
        """Zapíše událost procesu do crash-safe logu, pokud je logger připojen."""
        if self._activity_logger is not None:
            self._activity_logger.log_event(self._actor_label, event_type, detail)

    def _flush_pending_solutions(self):
        """Zapíše lokálně nastřádaný počet řešení do sdílených 64bitových čítačů."""
        if self._pending_solutions <= 0:
            return
        delta = self._pending_solutions
        self._pending_solutions = 0
        with self._shared_channels["found_count"].get_lock():
            self._shared_channels["found_count"].value += delta
        self._shared_channels["worker_found_schedules"][self._worker_index] += delta

    def _wait_if_paused(self):
        """Pozastaví proces na primitivu Event bez spotřeby CPU při aktivní pauze."""
        run_event = self._shared_channels["run_event"]
        stop_event = self._shared_channels["stop_event"]
        if not run_event.is_set() and not stop_event.is_set():
            self._flush_pending_solutions()
            self._shared_channels["worker_states"][self._worker_index] = WORKER_PAUSED
            self._log("PAUSED", "Proces pozastaven a čeká na signál RESUME.")
            run_event.wait()
            if not stop_event.is_set():
                self._shared_channels["worker_states"][self._worker_index] = WORKER_WORKING
                self._log("RESUMED", "Proces obnovil výpočet po pauze.")

    def _record_solution(self, valid_assignments: list):
        """Atomicky započítá nalezený rozpis a případně jej odešle do výstupní fronty."""
        if self._mode != MODE_LIMIT and self._storage_is_full:
            self._pending_solutions += 1
            if self._pending_solutions >= TELEMETRY_FLUSH_INTERVAL:
                self._flush_pending_solutions()
            return

        should_enqueue = False
        found_count = self._shared_channels["found_count"]
        stored_count = self._shared_channels["stored_count"]
        with found_count.get_lock():
            if self._mode == MODE_LIMIT and found_count.value >= self._limit_count:
                self._shared_channels["stop_event"].set()
                return
            found_count.value += 1
            if stored_count.value < self._max_stored_schedules:
                stored_count.value += 1
                should_enqueue = True
            if stored_count.value >= self._max_stored_schedules:
                self._storage_is_full = True
            if self._mode == MODE_LIMIT and found_count.value >= self._limit_count:
                self._shared_channels["stop_event"].set()

        self._shared_channels["worker_found_schedules"][self._worker_index] += 1
        if should_enqueue:
            self._shared_channels["result_queue"].put(tuple(valid_assignments))

    def run(self):
        """Hlavní smyčka procesu odebírající disjunktní prefixové úlohy z fronty až do ukončení."""
        self._shared_channels["worker_pids"][self._worker_index] = os.getpid()
        self._shared_channels["worker_states"][self._worker_index] = WORKER_IDLE
        self._log("PROCESS_START", "Výpočetní proces spuštěn.")

        try:
            solver = SequentialSolver(self._scenario)
            stop_event = self._shared_channels["stop_event"]
            while not stop_event.is_set():
                self._wait_if_paused()
                if stop_event.is_set():
                    break
                try:
                    task_item = self._shared_channels["task_queue"].get(timeout=0.05)
                except Empty:
                    continue
                if task_item is None:
                    self._log("SENTINEL_RECEIVED", "Přijat ukončovací token None, fronta úloh je vyčerpána.")
                    break
                if stop_event.is_set():
                    break
                self._process_single_task(solver, task_item[0], task_item[1])
        except Exception as error:
            self._log("PROCESS_ERROR", f"Neočekávaná chyba procesu: {error}")
            raise
        finally:
            self._flush_pending_solutions()
            self._shared_channels["worker_current_task"][self._worker_index] = -1
            self._shared_channels["worker_states"][self._worker_index] = WORKER_FINISHED
            self._log(
                "PROCESS_EXIT",
                f"Proces ukončen (uzly: {self._shared_channels['worker_visited_nodes'][self._worker_index]}, "
                f"nalezeno: {self._shared_channels['worker_found_schedules'][self._worker_index]}).",
            )

    def _process_single_task(self, solver: SequentialSolver, task_identifier: int, prefix_assignments: list):
        """Prohledá jeden prefixový podstrom a průběžně aktualizuje sdílenou telemetrii."""
        visited_array = self._shared_channels["worker_visited_nodes"]
        run_event = self._shared_channels["run_event"]
        stop_event = self._shared_channels["stop_event"]
        self._shared_channels["worker_states"][self._worker_index] = WORKER_WORKING
        self._shared_channels["worker_current_task"][self._worker_index] = task_identifier
        self._log("TASK_START", f"Zahájeno prohledávání úlohy č. {task_identifier}.")
        pending_nodes = [0]

        def handle_node_visited():
            """Průběžně zapisuje navštívené uzly po dávkách a kontroluje pauzu."""
            pending_nodes[0] += 1
            if pending_nodes[0] >= TELEMETRY_FLUSH_INTERVAL:
                visited_array[self._worker_index] += pending_nodes[0]
                pending_nodes[0] = 0
                self._wait_if_paused()

        def check_should_stop() -> bool:
            """Zajistí reakci na pauzu a vrátí True při požadavku na ukončení."""
            if not run_event.is_set() and not stop_event.is_set():
                if pending_nodes[0] > 0:
                    visited_array[self._worker_index] += pending_nodes[0]
                    pending_nodes[0] = 0
                self._wait_if_paused()
            return stop_event.is_set()

        visited_in_task = solver.search_from_prefix(
            prefix_assignments, self._start_slot_index, self._record_solution, check_should_stop, handle_node_visited
        )
        if pending_nodes[0] > 0:
            visited_array[self._worker_index] += pending_nodes[0]
        self._flush_pending_solutions()
        if not stop_event.is_set():
            with self._shared_channels["completed_tasks_count"].get_lock():
                self._shared_channels["completed_tasks_count"].value += 1
            self._log("TASK_DONE", f"Dokončena úloha č. {task_identifier} (uzly: {visited_in_task}).")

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

    def __init__(
        self,
        worker_index: int,
        scenario: HospitalScenario,
        start_slot_index: int,
        mode: str,
        limit_count,
        max_stored_schedules: int,
        task_queue,
        result_queue,
        run_event,
        stop_event,
        found_count,
        stored_count,
        completed_tasks_count,
        worker_states,
        worker_current_task,
        worker_visited_nodes,
        worker_found_schedules,
        worker_pids,
        activity_logger=None,
    ):
        """
        Inicializuje výpočetní proces se sdílenými synchronizačními primitivy a frontami.

        :param worker_index: Pořadový index pracovníka (od 0).
        :param scenario: Scénář nemocnice, který se řeší.
        :param start_slot_index: Index směny, od níž začíná dohledávání za prefixem.
        :param mode: Režim běhu (UNLIMITED, LIMIT nebo TIMEOUT).
        :param limit_count: Cílový počet řešení pro režim LIMIT nebo None.
        :param max_stored_schedules: Maximální počet plných rozpisů odesílaných do result_queue.
        :param task_queue: Procesová fronta vstupních prefixových úloh.
        :param result_queue: Procesová fronta nalezených rozpisů.
        :param run_event: Událost povolující běh (clear = pauza, set = běh).
        :param stop_event: Událost signalizující okamžité ukončení výpočtu.
        :param found_count: Sdílené atomické počítadlo všech nalezených rozpisů (Value).
        :param stored_count: Sdílené počítadlo uložených rozpisů (Value).
        :param completed_tasks_count: Sdílené počítadlo dokončených prefixových úloh (Value).
        :param worker_states: Sdílené pole stavů pracovníků (Array).
        :param worker_current_task: Sdílené pole aktuálně řešených ID úloh (Array).
        :param worker_visited_nodes: Sdílené pole počtů navštívených uzlů (Array).
        :param worker_found_schedules: Sdílené pole počtů nalezených řešení pracovníkem (Array).
        :param worker_pids: Sdílené pole OS PID jednotlivých pracovníků (Array).
        :param activity_logger: Volitelný crash-safe logger činnosti.
        """
        super().__init__(name=f"Worker-{worker_index + 1}")
        self._worker_index = worker_index
        self._actor_label = f"Worker-{worker_index + 1}"
        self._scenario = scenario
        self._start_slot_index = start_slot_index
        self._mode = mode
        self._limit_count = limit_count
        self._max_stored_schedules = max_stored_schedules
        self._task_queue = task_queue
        self._result_queue = result_queue
        self._run_event = run_event
        self._stop_event = stop_event
        self._found_count = found_count
        self._stored_count = stored_count
        self._completed_tasks_count = completed_tasks_count
        self._worker_states = worker_states
        self._worker_current_task = worker_current_task
        self._worker_visited_nodes = worker_visited_nodes
        self._worker_found_schedules = worker_found_schedules
        self._worker_pids = worker_pids
        self._activity_logger = activity_logger
        self._storage_is_full = False
        self._pending_solutions = 0

    def _log(self, event_type: str, detail: str):
        """
        Zapíše událost tohoto procesu do crash-safe logu, pokud je logger připojen.

        :param event_type: Typ události.
        :param detail: Popis události.
        """
        if self._activity_logger is not None:
            self._activity_logger.log_event(self._actor_label, event_type, detail)

    def _flush_pending_solutions(self):
        """Zapíše lokálně nastřádaný počet řešení do sdílených čítačů pod jedním zámkem."""
        if self._pending_solutions <= 0:
            return
        delta = self._pending_solutions
        self._pending_solutions = 0
        with self._found_count.get_lock():
            self._found_count.value += delta
        self._worker_found_schedules[self._worker_index] += delta

    def _wait_if_paused(self):
        """Pozastaví proces na synchronizačním primitivu Event bez spotřeby CPU, je-li aktivní pauza."""
        if not self._run_event.is_set() and not self._stop_event.is_set():
            self._flush_pending_solutions()
            self._worker_states[self._worker_index] = WORKER_PAUSED
            self._log("PAUSED", "Proces pozastaven a čeká na signál RESUME.")
            self._run_event.wait()
            if not self._stop_event.is_set():
                self._worker_states[self._worker_index] = WORKER_WORKING
                self._log("RESUMED", "Proces obnovil výpočet po pauze.")

    def _record_solution(self, valid_assignments: list):
        """
        Atomicky započítá nalezený rozpis a odešle jej do výstupní fronty, pokud není plná kapacita.

        :param valid_assignments: Kompletní platné přiřazení lékařů na všechny směny.
        """
        if self._mode != MODE_LIMIT and self._storage_is_full:
            self._pending_solutions += 1
            if self._pending_solutions >= TELEMETRY_FLUSH_INTERVAL:
                self._flush_pending_solutions()
            return

        should_enqueue = False
        with self._found_count.get_lock():
            if self._mode == MODE_LIMIT and self._found_count.value >= self._limit_count:
                self._stop_event.set()
                return
            self._found_count.value += 1
            new_total = self._found_count.value
            if self._stored_count.value < self._max_stored_schedules:
                self._stored_count.value += 1
                should_enqueue = True
                if self._stored_count.value >= self._max_stored_schedules:
                    self._storage_is_full = True
            else:
                self._storage_is_full = True
            if self._mode == MODE_LIMIT and new_total >= self._limit_count:
                self._stop_event.set()

        self._worker_found_schedules[self._worker_index] += 1
        if should_enqueue:
            self._result_queue.put(tuple(valid_assignments))

    def run(self):
        """Hlavní výkonná metoda procesu přebírající prefixové úlohy z fronty až do ukončení."""
        self._worker_pids[self._worker_index] = os.getpid()
        self._worker_states[self._worker_index] = WORKER_IDLE
        self._log("PROCESS_START", "Výpočetní proces spuštěn.")

        try:
            solver = SequentialSolver(self._scenario)
            while not self._stop_event.is_set():
                self._wait_if_paused()
                if self._stop_event.is_set():
                    break

                try:
                    task_item = self._task_queue.get(timeout=0.05)
                except Empty:
                    continue

                if task_item is None:
                    self._log("SENTINEL_RECEIVED", "Přijat ukončovací token None, fronta úloh je vyčerpána.")
                    break

                task_identifier, prefix_assignments = task_item
                if self._stop_event.is_set():
                    break

                self._process_single_task(solver, task_identifier, prefix_assignments)
        except Exception as error:
            self._log("PROCESS_ERROR", f"Neočekávaná chyba procesu: {error}")
            raise
        finally:
            self._flush_pending_solutions()
            self._worker_current_task[self._worker_index] = -1
            self._worker_states[self._worker_index] = WORKER_FINISHED
            self._log(
                "PROCESS_EXIT",
                f"Proces ukončen (prohledáno uzlů: {self._worker_visited_nodes[self._worker_index]}, "
                f"nalezeno rozpisů: {self._worker_found_schedules[self._worker_index]}).",
            )

    def _process_single_task(self, solver: SequentialSolver, task_identifier: int, prefix_assignments: list):
        """
        Zpracuje jednu prefixovou úlohu a průběžně aktualizuje sdílenou telemetrii procesu.

        :param solver: Instance backtracking řešiče.
        :param task_identifier: Číselný identifikátor úlohy.
        :param prefix_assignments: Počáteční obsazení směn definující podstrom.
        """
        self._worker_states[self._worker_index] = WORKER_WORKING
        self._worker_current_task[self._worker_index] = task_identifier
        self._log("TASK_START", f"Zahájeno prohledávání úlohy č. {task_identifier}.")

        pending_nodes = [0]

        def handle_node_visited():
            """Průběžně zapisuje přírůstky navštívených uzlů a kontroluje požadavek na pauzu."""
            pending_nodes[0] += 1
            if pending_nodes[0] >= TELEMETRY_FLUSH_INTERVAL:
                self._worker_visited_nodes[self._worker_index] += pending_nodes[0]
                pending_nodes[0] = 0
                self._wait_if_paused()

        def check_should_stop() -> bool:
            """
            Ověří, zda má proces okamžitě přerušit prohledávání podstromu.

            :return: True, pokud byl nastaven stop_event, jinak False.
            """
            if not self._run_event.is_set() and not self._stop_event.is_set():
                if pending_nodes[0] > 0:
                    self._worker_visited_nodes[self._worker_index] += pending_nodes[0]
                    pending_nodes[0] = 0
                self._wait_if_paused()
            return self._stop_event.is_set()

        visited_in_task = solver.search_from_prefix(
            prefix_assignments=prefix_assignments,
            start_slot_index=self._start_slot_index,
            on_solution=self._record_solution,
            should_stop=check_should_stop,
            on_node_visited=handle_node_visited,
        )

        if pending_nodes[0] > 0:
            self._worker_visited_nodes[self._worker_index] += pending_nodes[0]
            pending_nodes[0] = 0
        self._flush_pending_solutions()

        if not self._stop_event.is_set():
            with self._completed_tasks_count.get_lock():
                self._completed_tasks_count.value += 1
            self._log(
                "TASK_DONE",
                f"Dokončena úloha č. {task_identifier} (navštíveno uzlů: {visited_in_task}).",
            )

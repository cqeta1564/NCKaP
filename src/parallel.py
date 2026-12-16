"""Fyzicky paralelní výpočetní engine (multiprocessing): WorkerProcess a ParallelCoordinator."""

import multiprocessing
import os
from queue import Empty
import threading
import time

from src.model import HospitalScenario, Schedule
from src.solver import SequentialSolver
from src.storage import ActivityLogger

MODE_UNLIMITED = "UNLIMITED"
MODE_LIMIT = "LIMIT"
MODE_TIMEOUT = "TIMEOUT"
ALLOWED_MODES = (MODE_UNLIMITED, MODE_LIMIT, MODE_TIMEOUT)

WORKER_IDLE = 0
WORKER_WORKING = 1
WORKER_PAUSED = 2
WORKER_FINISHED = 3
WORKER_LABELS = {WORKER_IDLE: "ČEKÁ", WORKER_WORKING: "PRACUJE", WORKER_PAUSED: "POZASTAVEN", WORKER_FINISHED: "DOKONČEN"}

STATUS_IDLE = "IDLE"
STATUS_RUNNING = "RUNNING"
STATUS_PAUSED = "PAUSED"
STATUS_COMPLETED = "COMPLETED"
STATUS_STOPPED = "STOPPED"
STATUS_TIMEOUT = "TIMEOUT"
STATUS_INFEASIBLE = "INFEASIBLE"


class WorkerProcess(multiprocessing.Process):
    """Samostatný OS proces prohledávající přidělené disjunktní podstromy rozpisů."""

    def __init__(self, worker_index: int, scenario: HospitalScenario, start_slot: int,
                 config: dict, channels: dict, logger=None):
        """Inicializuje výpočetní proces se sdílenými IPC kanály a konfigurací běhu."""
        super().__init__(name=f"Worker-{worker_index + 1}")
        self._index = worker_index
        self._label = f"Worker-{worker_index + 1}"
        self.scenario = scenario
        self._start_slot = start_slot
        self._mode = config["mode"]
        self._limit = config["limit_count"]
        self._max_stored = config["max_stored_schedules"]
        self._channels = channels
        self._logger = logger

    def _log(self, event_type: str, detail: str):
        """Zapíše událost do crash-safe logu, pokud je logger připojen."""
        if self._logger is not None:
            self._logger.log_event(self._label, event_type, detail)

    def _wait_if_paused(self):
        """Blokujícím voláním Event.wait() pozastaví proces bez vytěžování CPU."""
        run_event = self._channels["run_event"]
        stop_event = self._channels["stop_event"]
        if not run_event.is_set() and not stop_event.is_set():
            self._channels["states"][self._index] = WORKER_PAUSED
            self._log("PAUSED", "Proces pozastaven.")
            run_event.wait()
            if not stop_event.is_set():
                self._channels["states"][self._index] = WORKER_WORKING
                self._log("RESUMED", "Proces obnoven.")

    def _record_solution(self, valid_assignments: list):
        """Atomicky započítá nalezený rozpis a případně jej odešle do výstupní fronty."""
        found_count = self._channels["found_count"]
        stored_count = self._channels["stored_count"]
        should_enqueue = False
        with found_count.get_lock():
            if self._mode == MODE_LIMIT and found_count.value >= self._limit:
                self._channels["stop_event"].set()
                return
            found_count.value += 1
            if stored_count.value < self._max_stored:
                stored_count.value += 1
                should_enqueue = True
            if self._mode == MODE_LIMIT and found_count.value >= self._limit:
                self._channels["stop_event"].set()
        self._channels["found_per_worker"][self._index] += 1
        if should_enqueue:
            self._channels["result_queue"].put(tuple(valid_assignments))

    def run(self):
        """Hlavní smyčka procesu přebírající úlohy z fronty až po ukončovací token None."""
        self._channels["pids"][self._index] = os.getpid()
        self._channels["states"][self._index] = WORKER_IDLE
        self._log("START", "Výpočetní proces spuštěn.")
        try:
            solver = SequentialSolver(self.scenario)
            stop_event = self._channels["stop_event"]
            while not stop_event.is_set():
                self._wait_if_paused()
                if stop_event.is_set():
                    break
                try:
                    task_item = self._channels["task_queue"].get(timeout=0.05)
                except Empty:
                    continue
                if task_item is None or stop_event.is_set():
                    break
                self._process_task(solver, task_item[0], task_item[1])
        finally:
            self._channels["current_task"][self._index] = -1
            self._channels["states"][self._index] = WORKER_FINISHED
            self._log("EXIT", f"Proces ukončen (nalezeno: {self._channels['found_per_worker'][self._index]}).")

    def _process_task(self, solver: SequentialSolver, task_identifier: int, prefix: list):
        """Prohledá jeden disjunktní prefixový podstrom a aktualizuje telemetrii."""
        visited_array = self._channels["visited_nodes"]
        run_event = self._channels["run_event"]
        stop_event = self._channels["stop_event"]
        self._channels["states"][self._index] = WORKER_WORKING
        self._channels["current_task"][self._index] = task_identifier
        self._log("TASK_START", f"Úloha č. {task_identifier}")
        pending_nodes = [0]

        def on_node():
            """Průběžně po dávkách zapisuje prohledané uzly a kontroluje pauzu."""
            pending_nodes[0] += 1
            if pending_nodes[0] >= 256:
                visited_array[self._index] += pending_nodes[0]
                pending_nodes[0] = 0
                self._wait_if_paused()

        def should_stop() -> bool:
            """Reaguje na pauzu a vrací True při požadavku na zastavení."""
            if not run_event.is_set() and not stop_event.is_set():
                visited_array[self._index] += pending_nodes[0]
                pending_nodes[0] = 0
                self._wait_if_paused()
            return stop_event.is_set()

        solver.search_from_prefix(prefix, self._start_slot, self._record_solution, should_stop, on_node)
        visited_array[self._index] += pending_nodes[0]
        if not stop_event.is_set():
            with self._channels["completed_tasks"].get_lock():
                self._channels["completed_tasks"].value += 1
            self._log("TASK_DONE", f"Úloha č. {task_identifier} dokončena.")


class ParallelCoordinator:
    """Řídí životní cyklus procesů, interaktivní pauzu/obnovení, timeout a sběr výsledků."""

    def __init__(self, log_directory: str = "logs"):
        """Inicializuje koordinátor v klidovém stavu bez automatického spuštění výpočtu."""
        self._log_directory = log_directory
        self._lock = threading.Lock()
        self._status = STATUS_IDLE
        self.scenario = None
        self._worker_count = max(1, os.cpu_count() or 2)
        self._mode = MODE_UNLIMITED
        self._limit_count = 1
        self._timeout_seconds = 10.0
        self._max_stored = 100
        self._workers = []
        self._channels = None
        self._finished = threading.Event()
        self._finished.set()
        self._schedules = []
        self._total_tasks = 0
        self._prefix_nodes = 0
        self._message = ""
        self._elapsed_seconds = 0.0
        self._resume_timestamp = None
        self.activity_logger = None

    def configure(self, scenario: HospitalScenario, worker_count: int = 2, mode: str = MODE_UNLIMITED,
                  limit_count: int = 1, timeout_seconds: float = 10.0, max_stored_schedules: int = 100):
        """Nastaví scénář a parametry běhu před spuštěním výpočtu."""
        normalized_mode = str(mode).strip().upper()
        if not isinstance(scenario, HospitalScenario) or type(worker_count) is not int or worker_count < 1:
            raise ValueError("Neplatný scénář nebo počet procesů.")
        if normalized_mode not in ALLOWED_MODES:
            raise ValueError(f"Nepovolený režim: {mode}.")
        if normalized_mode == MODE_LIMIT and (type(limit_count) is not int or limit_count < 1):
            raise ValueError("Limit řešení musí být celé číslo alespoň 1.")
        if normalized_mode == MODE_TIMEOUT and float(timeout_seconds) <= 0.0:
            raise ValueError("Časový limit musí být kladné číslo.")
        with self._lock:
            if self._status in (STATUS_RUNNING, STATUS_PAUSED):
                raise RuntimeError("Nelze měnit konfiguraci za běhu výpočtu.")
            self.scenario = scenario
            self._worker_count = worker_count
            self._mode = normalized_mode
            self._limit_count = limit_count
            self._timeout_seconds = float(timeout_seconds)
            self._max_stored = max_stored_schedules

    def is_active(self) -> bool:
        """Zjistí, zda výpočet právě běží nebo je pozastaven."""
        with self._lock:
            return self._status in (STATUS_RUNNING, STATUS_PAUSED)

    def get_collected_schedules(self) -> list:
        """Vrátí kopii seznamu dosud nasbíraných rozpisů Schedule."""
        with self._lock:
            return list(self._schedules)

    def _elapsed_unlocked(self) -> float:
        """Spočítá čistý aktivní čas běhu při již drženém zámku."""
        return self._elapsed_seconds + (0.0 if self._resume_timestamp is None else time.perf_counter() - self._resume_timestamp)

    def start(self) -> bool:
        """Zahájí paralelní prohledávání na pozadí bez blokování konzole."""
        with self._lock:
            if self.scenario is None or self._status in (STATUS_RUNNING, STATUS_PAUSED):
                return False
            log_path = os.path.join(self._log_directory, f"activity_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log")
            self.activity_logger = ActivityLogger(log_path, multiprocessing.Lock())
            self.activity_logger.log_event("Coordinator", "INIT", f"{self.scenario.hospital_name} ({self._mode})")
            self._schedules = []
            self._elapsed_seconds = 0.0
            self._resume_timestamp = time.perf_counter()

            solver = SequentialSolver(self.scenario)
            feasible, self._message = solver.check_feasibility()
            if not feasible:
                self._status = STATUS_INFEASIBLE
                self._elapsed_seconds = time.perf_counter() - self._resume_timestamp
                self._resume_timestamp = None
                self._total_tasks = 0
                self._prefix_nodes = 0
                self._finished.set()
                self.activity_logger.log_event("Coordinator", "INFEASIBLE", self._message)
                return True

            max_depth = max(1, len(self.scenario.shift_slots) - 1)
            prefixes, start_slot, self._prefix_nodes = solver.generate_prefixes(max(self._worker_count * 4, 8), max_depth)
            self._total_tasks = len(prefixes)
            if len(prefixes) == 0:
                self._status = STATUS_COMPLETED
                self._resume_timestamp = None
                self._finished.set()
                return True

            self._spawn_workers(prefixes, start_slot)
            self._finished.clear()
            self._status = STATUS_RUNNING
            threading.Thread(target=self._supervise, daemon=True).start()
            return True

    def _spawn_workers(self, prefixes: list, start_slot: int):
        """Vytvoří fronty, sdílené primitivy a spustí výpočetní procesy."""
        task_queue = multiprocessing.Queue()
        for index in range(len(prefixes)):
            task_queue.put((index + 1, prefixes[index]))
        for unused_index in range(self._worker_count):
            task_queue.put(None)

        run_event = multiprocessing.Event()
        run_event.set()
        self._channels = {
            "task_queue": task_queue,
            "result_queue": multiprocessing.Queue(),
            "run_event": run_event,
            "stop_event": multiprocessing.Event(),
            "found_count": multiprocessing.Value("q", 0),
            "stored_count": multiprocessing.Value("i", 0),
            "completed_tasks": multiprocessing.Value("i", 0),
            "states": multiprocessing.Array("i", [WORKER_IDLE] * self._worker_count),
            "current_task": multiprocessing.Array("i", [-1] * self._worker_count),
            "visited_nodes": multiprocessing.Array("q", [0] * self._worker_count),
            "found_per_worker": multiprocessing.Array("q", [0] * self._worker_count),
            "pids": multiprocessing.Array("i", [0] * self._worker_count),
        }
        config = {
            "mode": self._mode,
            "limit_count": self._limit_count if self._mode == MODE_LIMIT else None,
            "max_stored_schedules": min(self._max_stored, self._limit_count) if self._mode == MODE_LIMIT else self._max_stored,
        }
        self._workers = [
            WorkerProcess(index, self.scenario, start_slot, config, self._channels, self.activity_logger)
            for index in range(self._worker_count)
        ]
        for worker in self._workers:
            worker.start()

    def _supervise(self):
        """Dohledové vlákno průběžně sbírající výsledky, hlídající TIMEOUT a uklízející procesy."""
        timeout_expired = False
        stopped_by_user = False
        while True:
            self._drain_results()
            with self._lock:
                current_status = self._status
                elapsed = self._elapsed_unlocked()
                if current_status == STATUS_STOPPED:
                    stopped_by_user = True
            if self._mode == MODE_TIMEOUT and not timeout_expired and current_status == STATUS_RUNNING and elapsed >= self._timeout_seconds:
                timeout_expired = True
                self._channels["stop_event"].set()
                self._channels["run_event"].set()
            if not any(worker.is_alive() for worker in self._workers):
                break
            time.sleep(0.02)

        self._drain_results()
        self._drain_queue(self._channels["task_queue"])
        for worker in self._workers:
            worker.join(timeout=2.0)
        self._drain_results()
        for queue_name in ("task_queue", "result_queue"):
            self._drain_queue(self._channels[queue_name])
            self._channels[queue_name].close()
            self._channels[queue_name].join_thread()

        with self._lock:
            if self._resume_timestamp is not None:
                self._elapsed_seconds += time.perf_counter() - self._resume_timestamp
                self._resume_timestamp = None
            if self._status == STATUS_STOPPED or stopped_by_user:
                self._status = STATUS_STOPPED
            elif timeout_expired:
                self._status = STATUS_TIMEOUT
            else:
                self._status = STATUS_COMPLETED
            self.activity_logger.log_event("Supervisor", "END", f"Stav={self._status}, nalezeno={self._channels['found_count'].value}")
        self._finished.set()

    def _drain_results(self):
        """Odebere dostupné rozpisy z výstupní fronty do paměti koordinátoru."""
        while True:
            try:
                raw = self._channels["result_queue"].get_nowait()
            except (Empty, OSError):
                break
            with self._lock:
                self._schedules.append(Schedule(list(raw)))

    @staticmethod
    def _drain_queue(target_queue):
        """Vyprázdní zbývající prvky z procesové fronty před uzavřením."""
        while True:
            try:
                target_queue.get_nowait()
            except (Empty, OSError):
                break

    def pause(self) -> bool:
        """Pozastaví všechny výpočetní procesy vymazáním primitiva Event."""
        with self._lock:
            if self._status != STATUS_RUNNING:
                return False
            self._channels["run_event"].clear()
            self._elapsed_seconds += time.perf_counter() - self._resume_timestamp
            self._resume_timestamp = None
            self._status = STATUS_PAUSED
        self.activity_logger.log_event("Coordinator", "PAUSE", "Výpočet pozastaven.")
        return True

    def resume(self) -> bool:
        """Obnoví pozastavený výpočet nastavením primitiva Event."""
        with self._lock:
            if self._status != STATUS_PAUSED:
                return False
            self._resume_timestamp = time.perf_counter()
            self._status = STATUS_RUNNING
            self._channels["run_event"].set()
        self.activity_logger.log_event("Coordinator", "RESUME", "Výpočet obnoven.")
        return True

    def stop(self) -> bool:
        """Bezodkladně a čistě ukončí výpočet i všechny pracovní procesy."""
        with self._lock:
            if self._status not in (STATUS_RUNNING, STATUS_PAUSED):
                return False
            if self._resume_timestamp is not None:
                self._elapsed_seconds += time.perf_counter() - self._resume_timestamp
                self._resume_timestamp = None
            self._status = STATUS_STOPPED
            self._channels["stop_event"].set()
            self._channels["run_event"].set()
        self._finished.wait(timeout=5.0)
        for worker in self._workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1.0)
        return True

    def restart(self) -> bool:
        """Ukončí běžící výpočet a spustí jej znovu od začátku."""
        if self.is_active():
            self.stop()
        return self.start()

    def wait_until_finished(self, timeout=None) -> bool:
        """Počká na dokončení probíhajícího výpočtu."""
        return self._finished.wait(timeout=timeout)

    def get_status(self) -> dict:
        """Vrátí okamžitý přehled stavu výpočtu i činnosti každého procesu."""
        with self._lock:
            status_code = self._status
            elapsed = self._elapsed_unlocked()
            stored_count = len(self._schedules)
            hospital_name = self.scenario.hospital_name if self.scenario is not None else "(nenastaveno)"
            total_tasks = self._total_tasks
            prefix_nodes = self._prefix_nodes
            message = self._message

        workers = []
        nodes_sum = 0
        found_total = 0
        completed_tasks = 0
        if self._channels is not None:
            found_total = self._channels["found_count"].value
            completed_tasks = self._channels["completed_tasks"].value
            for index in range(self._worker_count):
                visited = self._channels["visited_nodes"][index]
                nodes_sum += visited
                workers.append({
                    "worker_name": f"Worker-{index + 1}",
                    "pid": self._channels["pids"][index],
                    "state": WORKER_LABELS.get(self._channels["states"][index], "?"),
                    "current_task": self._channels["current_task"][index],
                    "visited_nodes": visited,
                    "found_schedules": self._channels["found_per_worker"][index],
                })
        return {
            "status": status_code,
            "hospital_name": hospital_name,
            "mode": self._mode,
            "elapsed_seconds": elapsed,
            "found_count": found_total,
            "stored_schedules_count": stored_count,
            "completed_tasks": completed_tasks,
            "total_tasks": total_tasks,
            "total_visited_nodes": prefix_nodes + nodes_sum,
            "feasibility_message": message,
            "log_file_path": self.activity_logger.log_file_path if self.activity_logger is not None else None,
            "workers": workers,
        }

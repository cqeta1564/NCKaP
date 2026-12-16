"""Modul koordinující fyzicky paralelní výpočetní procesy, synchronizaci a sběr výsledků."""

import multiprocessing
import os
from queue import Empty
import threading
import time

from src.engine.sequential_solver import SequentialSolver
from src.engine.worker_process import (
    ALLOWED_EXECUTION_MODES,
    MODE_LIMIT,
    MODE_TIMEOUT,
    MODE_UNLIMITED,
    WORKER_IDLE,
    WORKER_STATE_LABELS,
    WorkerProcess,
)
from src.model.hospital_scenario import HospitalScenario
from src.model.schedule import Schedule
from src.storage.activity_logger import ActivityLogger

STATUS_IDLE = "IDLE"
STATUS_RUNNING = "RUNNING"
STATUS_PAUSED = "PAUSED"
STATUS_COMPLETED = "COMPLETED"
STATUS_STOPPED = "STOPPED"
STATUS_TIMEOUT = "TIMEOUT"
STATUS_INFEASIBLE = "INFEASIBLE"


class ParallelCoordinator:
    """Řídí životní cyklus výpočetních procesů, interaktivní pauzu/obnovení a sběr výsledků."""

    def __init__(self, log_directory: str = "logs"):
        """Inicializuje koordinátor v klidovém stavu bez automatického spuštění výpočtu."""
        self._log_directory = log_directory
        self._state_lock = threading.Lock()
        self._status = STATUS_IDLE
        self._scenario = None
        self._worker_count = max(1, os.cpu_count() or 2)
        self._mode = MODE_UNLIMITED
        self._limit_count = 1
        self._timeout_seconds = 10.0
        self._max_stored_schedules = 100
        self._workers = []
        self._shared_channels = None
        self._finished_event = threading.Event()
        self._finished_event.set()
        self._collected_schedules = []
        self._total_prefix_tasks = 0
        self._prefix_visited_nodes = 0
        self._feasibility_message = ""
        self._accumulated_seconds = 0.0
        self._last_resume_timestamp = None
        self._activity_logger = None

    @property
    def activity_logger(self):
        """Vrátí logger posledního nebo probíhajícího výpočtu."""
        return self._activity_logger

    @property
    def scenario(self):
        """Vrátí scénář nemocnice příslušející k probíhajícímu či poslednímu výpočtu."""
        with self._state_lock:
            return self._scenario

    def configure(self, scenario: HospitalScenario, worker_count: int = 2, mode: str = MODE_UNLIMITED,
                  limit_count: int = 1, timeout_seconds: float = 10.0, max_stored_schedules: int = 100):
        """Nastaví scénář a parametry paralelního běhu před zahájením výpočtu.

        :param scenario: Instance HospitalScenario k vyřešení.
        :param worker_count: Počet výpočetních procesů (alespoň 1).
        :param mode: Režim výpočtu (UNLIMITED, LIMIT nebo TIMEOUT).
        :param limit_count: Cílový počet rozpisů pro režim LIMIT.
        :param timeout_seconds: Časový limit v sekundách pro režim TIMEOUT.
        :param max_stored_schedules: Maximální počet plných rozpisů v paměti.
        """
        if not isinstance(scenario, HospitalScenario):
            raise ValueError("Koordinátor vyžaduje platnou instanci HospitalScenario.")
        if type(worker_count) is not int or worker_count < 1:
            raise ValueError("Počet procesů musí být celé číslo alespoň 1.")
        normalized_mode = str(mode).strip().upper()
        if normalized_mode not in ALLOWED_EXECUTION_MODES:
            raise ValueError(f"Nepovolený režim výpočtu: {mode}.")
        if normalized_mode == MODE_LIMIT and (type(limit_count) is not int or limit_count < 1):
            raise ValueError("Pro režim LIMIT musí být limit_count celé číslo alespoň 1.")
        if normalized_mode == MODE_TIMEOUT and (type(timeout_seconds) not in (int, float) or float(timeout_seconds) <= 0.0):
            raise ValueError("Pro režim TIMEOUT musí být timeout_seconds kladné číslo.")
        if type(max_stored_schedules) is not int or max_stored_schedules < 1:
            raise ValueError("Kapacita ukládaných rozpisů musí být kladné celé číslo.")

        with self._state_lock:
            if self._status in (STATUS_RUNNING, STATUS_PAUSED):
                raise RuntimeError("Nelze měnit konfiguraci během probíhajícího výpočtu.")
            self._scenario = scenario
            self._worker_count = worker_count
            self._mode = normalized_mode
            self._limit_count = limit_count
            self._timeout_seconds = float(timeout_seconds)
            self._max_stored_schedules = max_stored_schedules

    def is_active(self) -> bool:
        """Zjistí, zda výpočet právě běží nebo je pozastaven."""
        with self._state_lock:
            return self._status in (STATUS_RUNNING, STATUS_PAUSED)

    def _compute_elapsed_unlocked(self) -> float:
        """Spočítá čistý aktivní čas běhu při již drženém zámku _state_lock."""
        elapsed = self._accumulated_seconds
        if self._last_resume_timestamp is not None:
            elapsed += time.perf_counter() - self._last_resume_timestamp
        return elapsed

    def get_collected_schedules(self) -> list:
        """Vrátí kopii seznamu dosud posbíraných rozpisů Schedule."""
        with self._state_lock:
            return list(self._collected_schedules)

    def start(self) -> bool:
        """Zahájí fyzicky paralelní vyhledávání rozpisů na pozadí bez blokování UI."""
        with self._state_lock:
            if self._scenario is None:
                raise RuntimeError("Před spuštěním výpočtu musí být nastaven scénář nemocnice.")
            if self._status in (STATUS_RUNNING, STATUS_PAUSED):
                return False

            log_path = os.path.join(
                self._log_directory, f"activity_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log"
            )
            self._activity_logger = ActivityLogger(log_path, multiprocessing.Lock())
            self._activity_logger.log_event(
                "Coordinator", "CALCULATION_INIT",
                f"Scénář='{self._scenario.hospital_name}', procesy={self._worker_count}, režim={self._mode}.",
            )
            self._collected_schedules = []
            self._accumulated_seconds = 0.0
            self._last_resume_timestamp = time.perf_counter()

            solver = SequentialSolver(self._scenario)
            is_feasible, message = solver.check_feasibility()
            self._feasibility_message = message
            if not is_feasible:
                self._finish_immediately(STATUS_INFEASIBLE, "INFEASIBLE", message)
                return True

            total_slots = len(self._scenario.shift_slots)
            max_depth = max(1, total_slots - 1) if total_slots > 1 else 1
            prefixes, start_slot_index, visited_nodes = solver.generate_prefixes(max(self._worker_count * 4, 8), max_depth)
            self._prefix_visited_nodes = visited_nodes
            self._total_prefix_tasks = len(prefixes)
            if len(prefixes) == 0:
                self._finish_immediately(STATUS_COMPLETED, "NO_PREFIXES", "Žádný platný prefix neexistuje (0 řešení).")
                return True

            self._initialize_workers(prefixes, start_slot_index)
            self._finished_event.clear()
            self._status = STATUS_RUNNING
            for worker in self._workers:
                worker.start()
            threading.Thread(target=self._supervise_execution, name="CoordinatorSupervisorThread", daemon=True).start()
            return True

    def _finish_immediately(self, status_code: str, log_event: str, detail: str):
        """Ukončí start bez spuštění procesů při neřešitelném nebo prázdném scénáři."""
        self._accumulated_seconds = time.perf_counter() - self._last_resume_timestamp
        self._last_resume_timestamp = None
        self._total_prefix_tasks = 0
        self._prefix_visited_nodes = 0
        self._status = status_code
        self._finished_event.set()
        self._activity_logger.log_event("Coordinator", log_event, detail)

    def _initialize_workers(self, prefixes: list, start_slot_index: int):
        """Vytvoří IPC fronty, synchronizační primitivy, sdílenou telemetrii a procesy."""
        run_event = multiprocessing.Event()
        run_event.set()
        task_queue = multiprocessing.Queue()
        for task_index in range(len(prefixes)):
            task_queue.put((task_index + 1, prefixes[task_index]))
        for unused_index in range(self._worker_count):
            task_queue.put(None)

        self._shared_channels = {
            "task_queue": task_queue,
            "result_queue": multiprocessing.Queue(),
            "run_event": run_event,
            "stop_event": multiprocessing.Event(),
            "found_count": multiprocessing.Value("q", 0),
            "stored_count": multiprocessing.Value("i", 0),
            "completed_tasks_count": multiprocessing.Value("i", 0),
            "worker_states": multiprocessing.Array("i", [WORKER_IDLE] * self._worker_count),
            "worker_current_task": multiprocessing.Array("i", [-1] * self._worker_count),
            "worker_visited_nodes": multiprocessing.Array("q", [0] * self._worker_count),
            "worker_found_schedules": multiprocessing.Array("q", [0] * self._worker_count),
            "worker_pids": multiprocessing.Array("i", [0] * self._worker_count),
        }
        storage_limit = min(self._max_stored_schedules, self._limit_count) if self._mode == MODE_LIMIT else self._max_stored_schedules
        execution_config = {
            "mode": self._mode,
            "limit_count": self._limit_count if self._mode == MODE_LIMIT else None,
            "max_stored_schedules": storage_limit,
        }
        self._workers = [
            WorkerProcess(index, self._scenario, start_slot_index, execution_config, self._shared_channels, self._activity_logger)
            for index in range(self._worker_count)
        ]
        self._activity_logger.log_event(
            "Coordinator", "TASKS_ENQUEUED",
            f"Vloženo {len(prefixes)} disjunktních prefixových úloh (hloubka směn: {start_slot_index}).",
        )

    def _supervise_execution(self):
        """Vlákno na pozadí odebírající výsledky, hlídající TIMEOUT a čistě ukončující procesy."""
        timeout_expired = False
        stopped_by_user = False

        while True:
            self._drain_results()
            with self._state_lock:
                current_status = self._status
                elapsed = self._compute_elapsed_unlocked()
                if current_status == STATUS_STOPPED:
                    stopped_by_user = True

            if self._mode == MODE_TIMEOUT and not timeout_expired and current_status == STATUS_RUNNING and elapsed >= self._timeout_seconds:
                timeout_expired = True
                self._activity_logger.log_event(
                    "SupervisorThread", "TIMEOUT_REACHED", f"Vypršel limit {self._timeout_seconds:.2f} s, zastavuji procesy."
                )
                self._shared_channels["stop_event"].set()
                self._shared_channels["run_event"].set()

            if not any(worker.is_alive() for worker in self._workers):
                break
            time.sleep(0.02)

        self._drain_results()
        self._drain_queue_quietly(self._shared_channels["task_queue"])
        for worker in self._workers:
            worker.join(timeout=2.0)
        self._drain_results()
        self._close_queues()

        with self._state_lock:
            if self._last_resume_timestamp is not None:
                self._accumulated_seconds += time.perf_counter() - self._last_resume_timestamp
                self._last_resume_timestamp = None
            if self._status == STATUS_STOPPED or stopped_by_user:
                self._status = STATUS_STOPPED
            elif timeout_expired:
                self._status = STATUS_TIMEOUT
            else:
                self._status = STATUS_COMPLETED
            final_status = self._status
            final_found = self._shared_channels["found_count"].value
            final_elapsed = self._accumulated_seconds

        self._activity_logger.log_event(
            "SupervisorThread", "CALCULATION_END",
            f"Stav={final_status}, nalezeno={final_found}, aktivní čas={final_elapsed:.3f} s.",
        )
        self._finished_event.set()

    def _drain_results(self):
        """Odebere dostupné rozpisy z výstupní procesové fronty do paměti koordinátoru."""
        if self._shared_channels is None:
            return
        while True:
            try:
                raw_assignments = self._shared_channels["result_queue"].get_nowait()
            except (Empty, OSError):
                break
            with self._state_lock:
                self._collected_schedules.append(Schedule(list(raw_assignments)))

    @staticmethod
    def _drain_queue_quietly(target_queue):
        """Vyprázdní zbývající položky z procesové fronty před ukončením procesů."""
        while True:
            try:
                target_queue.get_nowait()
            except (Empty, OSError):
                break

    def _close_queues(self):
        """Uzavře meziprocesové fronty po bezpečném ukončení všech výpočetních procesů."""
        for queue_name in ("task_queue", "result_queue"):
            target_queue = self._shared_channels[queue_name]
            self._drain_queue_quietly(target_queue)
            try:
                target_queue.close()
                target_queue.join_thread()
            except OSError:
                pass

    def pause(self) -> bool:
        """Pozastaví všechny výpočetní procesy pomocí primitiva Event."""
        with self._state_lock:
            if self._status != STATUS_RUNNING or self._shared_channels is None:
                return False
            self._shared_channels["run_event"].clear()
            if self._last_resume_timestamp is not None:
                self._accumulated_seconds += time.perf_counter() - self._last_resume_timestamp
                self._last_resume_timestamp = None
            self._status = STATUS_PAUSED
        self._activity_logger.log_event("Coordinator", "PAUSE_COMMAND", "Uživatel pozastavil výpočet.")
        return True

    def resume(self) -> bool:
        """Obnoví pozastavený výpočet probuzením čekajících procesů."""
        with self._state_lock:
            if self._status != STATUS_PAUSED or self._shared_channels is None:
                return False
            self._last_resume_timestamp = time.perf_counter()
            self._status = STATUS_RUNNING
            self._shared_channels["run_event"].set()
        self._activity_logger.log_event("Coordinator", "RESUME_COMMAND", "Uživatel obnovil výpočet.")
        return True

    def stop(self) -> bool:
        """Bezodkladně a čistě ukončí běžící či pozastavený výpočet i všechny procesy."""
        with self._state_lock:
            if self._status not in (STATUS_RUNNING, STATUS_PAUSED):
                return False
            if self._last_resume_timestamp is not None:
                self._accumulated_seconds += time.perf_counter() - self._last_resume_timestamp
                self._last_resume_timestamp = None
            self._status = STATUS_STOPPED
            if self._shared_channels is not None:
                self._shared_channels["stop_event"].set()
                self._shared_channels["run_event"].set()

        if self._activity_logger is not None:
            self._activity_logger.log_event("Coordinator", "STOP_COMMAND", "Vyžádáno okamžité zastavení výpočtu.")
        self._finished_event.wait(timeout=5.0)
        for worker in self._workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1.0)
        return True

    def restart(self) -> bool:
        """Ukončí aktuální výpočet, vynuluje stav a zahájí vyhledávání znovu od začátku."""
        if self.is_active():
            self.stop()
        if self._activity_logger is not None:
            self._activity_logger.log_event("Coordinator", "RESTART_COMMAND", "Provádím restart výpočtu.")
        return self.start()

    def wait_until_finished(self, timeout=None) -> bool:
        """Počká na dokončení běžícího výpočtu do vypršení volitelného timeoutu."""
        return self._finished_event.wait(timeout=timeout)

    def get_status(self) -> dict:
        """Sestaví okamžitý přehled o celkovém stavu výpočtu i činnosti jednotlivých procesů."""
        with self._state_lock:
            status_code = self._status
            elapsed = self._compute_elapsed_unlocked()
            stored_count = len(self._collected_schedules)
            hospital_name = self._scenario.hospital_name if self._scenario is not None else "(nenastaveno)"
            total_tasks = self._total_prefix_tasks
            prefix_nodes = self._prefix_visited_nodes
            feasibility_message = self._feasibility_message

        workers_report = []
        workers_nodes = 0
        found_total = 0
        completed_tasks = 0
        if self._shared_channels is not None:
            found_total = self._shared_channels["found_count"].value
            completed_tasks = self._shared_channels["completed_tasks_count"].value
            for index in range(self._worker_count):
                visited = self._shared_channels["worker_visited_nodes"][index]
                workers_nodes += visited
                workers_report.append({
                    "worker_name": f"Worker-{index + 1}",
                    "pid": self._shared_channels["worker_pids"][index],
                    "state": WORKER_STATE_LABELS.get(self._shared_channels["worker_states"][index], "NEZNÁMÝ"),
                    "current_task": self._shared_channels["worker_current_task"][index],
                    "visited_nodes": visited,
                    "found_schedules": self._shared_channels["worker_found_schedules"][index],
                })

        return {
            "status": status_code,
            "hospital_name": hospital_name,
            "mode": self._mode,
            "limit_count": self._limit_count,
            "timeout_seconds": self._timeout_seconds,
            "worker_count": self._worker_count,
            "elapsed_seconds": elapsed,
            "found_count": found_total,
            "stored_schedules_count": stored_count,
            "completed_tasks": completed_tasks,
            "total_tasks": total_tasks,
            "total_visited_nodes": prefix_nodes + workers_nodes,
            "feasibility_message": feasibility_message,
            "log_file_path": self._activity_logger.log_file_path if self._activity_logger is not None else None,
            "workers": workers_report,
        }

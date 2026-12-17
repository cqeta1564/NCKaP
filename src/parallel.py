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

WORKER_LABELS = {0: "ČEKÁ", 1: "PRACUJE", 2: "POZASTAVEN", 3: "DOKONČEN"}
STATUS_IDLE = "IDLE"
STATUS_RUNNING = "RUNNING"
STATUS_PAUSED = "PAUSED"
STATUS_COMPLETED = "COMPLETED"
STATUS_STOPPED = "STOPPED"
STATUS_TIMEOUT = "TIMEOUT"
STATUS_INFEASIBLE = "INFEASIBLE"


class WorkerProcess(multiprocessing.Process):
    """Samostatný OS proces prohledávající disjunktní prefixy z fronty úloh."""

    def __init__(self, worker_index: int, scenario: HospitalScenario, start_slot: int,
                 mode: str, limit_count, max_stored: int, channels: dict, logger):
        """Inicializuje výpočetní proces se sdílenými kanály a loggerem."""
        super().__init__(name=f"Worker-{worker_index + 1}")
        self._index = worker_index
        self._scenario = scenario
        self._start_slot = start_slot
        self._mode = mode
        self._limit = limit_count
        self._max_stored = max_stored
        self._channels = channels
        self._logger = logger

    def _wait_if_paused(self):
        """Pozastaví proces na primitivu Event.wait() bez zátěže CPU."""
        run_event = self._channels["run_event"]
        stop_event = self._channels["stop_event"]
        if not run_event.is_set() and not stop_event.is_set():
            self._channels["states"][self._index] = 2
            self._logger.log_event(self.name, "PAUSED", "Proces pozastaven.")
            run_event.wait()
            if not stop_event.is_set():
                self._channels["states"][self._index] = 1
                self._logger.log_event(self.name, "RESUMED", "Proces obnoven.")

    def _record_solution(self, valid_assignments: list):
        """Atomicky započítá řešení a při volné kapacitě jej pošle do result_queue."""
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

    def _should_stop(self) -> bool:
        """Kontroluje pauzu a signál k okamžitému ukončení."""
        self._wait_if_paused()
        return self._channels["stop_event"].is_set()

    def run(self):
        """Přebírá prefixové úlohy z fronty až po ukončovací token None."""
        self._channels["pids"][self._index] = os.getpid()
        self._logger.log_event(self.name, "START", "Výpočetní proces spuštěn.")
        try:
            solver = SequentialSolver(self._scenario)
            stop_event = self._channels["stop_event"]
            while not stop_event.is_set():
                self._wait_if_paused()
                try:
                    task_item = self._channels["task_queue"].get(timeout=0.05)
                except Empty:
                    continue
                if task_item is None or stop_event.is_set():
                    break
                self._channels["states"][self._index] = 1
                self._logger.log_event(self.name, "TASK", f"Úloha č. {task_item[0]}")
                solver.search_from_prefix(task_item[1], self._start_slot, self._record_solution, self._should_stop)
        finally:
            self._channels["states"][self._index] = 3
            self._logger.log_event(self.name, "EXIT", f"Nalezeno: {self._channels['found_per_worker'][self._index]}")


class ParallelCoordinator:
    """Řídí procesy, pauzu/obnovení, timeout a průběžný sběr výsledků."""

    def __init__(self, log_directory: str = "logs"):
        """Inicializuje koordinátor v klidovém stavu bez automatického startu."""
        self._log_directory = log_directory
        self._lock = threading.Lock()
        self._status = STATUS_IDLE
        self.scenario = None
        self._worker_count = max(1, min(4, os.cpu_count() or 2))
        self._mode = MODE_UNLIMITED
        self._limit_count = 10
        self._timeout_seconds = 15.0
        self._max_stored = 100
        self._workers = []
        self._channels = None
        self._finished = threading.Event()
        self._finished.set()
        self._schedules = []
        self._start_time = 0.0
        self._elapsed = 0.0
        self._message = ""
        self.activity_logger = None

    def configure(self, scenario: HospitalScenario, worker_count: int = 2, mode: str = MODE_UNLIMITED,
                  limit_count: int = 10, timeout_seconds: float = 15.0, max_stored: int = 100):
        """Nastaví scénář a parametry výpočtu."""
        if worker_count < 1 or mode not in ALLOWED_MODES or (mode == MODE_LIMIT and limit_count < 1):
            raise ValueError("Neplatná konfigurace paralelního výpočtu.")
        with self._lock:
            self.scenario = scenario
            self._worker_count = worker_count
            self._mode = mode
            self._limit_count = limit_count
            self._timeout_seconds = float(timeout_seconds)
            self._max_stored = max_stored

    def is_active(self) -> bool:
        """Zjistí, zda výpočet běží nebo je pozastaven."""
        with self._lock:
            return self._status in (STATUS_RUNNING, STATUS_PAUSED)

    def get_collected_schedules(self) -> list:
        """Vrátí kopii dosud nasbíraných rozpisů."""
        with self._lock:
            return list(self._schedules)

    def start(self) -> bool:
        """Spustí paralelní vyhledávání rozpisů na pozadí."""
        with self._lock:
            if self.scenario is None or self._status in (STATUS_RUNNING, STATUS_PAUSED):
                return False
            log_path = os.path.join(self._log_directory, f"activity_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log")
            self.activity_logger = ActivityLogger(log_path, multiprocessing.Lock())
            self.activity_logger.log_event("Coordinator", "INIT", f"{self.scenario.hospital_name} ({self._mode})")
            self._schedules = []
            self._elapsed = 0.0
            self._start_time = time.perf_counter()

            solver = SequentialSolver(self.scenario)
            feasible, self._message = solver.check_feasibility()
            if not feasible:
                self._status = STATUS_INFEASIBLE
                self._finished.set()
                self.activity_logger.log_event("Coordinator", "INFEASIBLE", self._message)
                return True

            prefixes, start_slot = solver.generate_prefixes(max(self._worker_count * 4, 8))
            if len(prefixes) == 0:
                self._status = STATUS_COMPLETED
                self._finished.set()
                return True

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
                "states": multiprocessing.Array("i", [0] * self._worker_count),
                "found_per_worker": multiprocessing.Array("q", [0] * self._worker_count),
                "pids": multiprocessing.Array("i", [0] * self._worker_count),
            }
            storage_limit = min(self._max_stored, self._limit_count) if self._mode == MODE_LIMIT else self._max_stored
            self._workers = [
                WorkerProcess(index, self.scenario, start_slot, self._mode, self._limit_count, storage_limit, self._channels, self.activity_logger)
                for index in range(self._worker_count)
            ]
            for worker in self._workers:
                worker.start()
            self._finished.clear()
            self._status = STATUS_RUNNING
            threading.Thread(target=self._supervise, daemon=True).start()
            return True

    def _drain_results(self):
        """Odebere nalezené rozpisy z výstupní fronty do paměti."""
        while True:
            try:
                raw = self._channels["result_queue"].get_nowait()
            except (Empty, OSError):
                break
            with self._lock:
                self._schedules.append(Schedule(list(raw)))

    def _supervise(self):
        """Dohledové vlákno sbírající výsledky, hlídající TIMEOUT a ukončující procesy."""
        timeout_expired = False
        while any(worker.is_alive() for worker in self._workers):
            self._drain_results()
            if self._mode == MODE_TIMEOUT and self._status == STATUS_RUNNING and not timeout_expired:
                if time.perf_counter() - self._start_time >= self._timeout_seconds:
                    timeout_expired = True
                    self._channels["stop_event"].set()
                    self._channels["run_event"].set()
            time.sleep(0.02)

        self._drain_results()
        for worker in self._workers:
            worker.join(timeout=2.0)
        self._drain_results()
        for queue_name in ("task_queue", "result_queue"):
            while True:
                try:
                    self._channels[queue_name].get_nowait()
                except (Empty, OSError):
                    break
            self._channels[queue_name].close()
            self._channels[queue_name].join_thread()

        with self._lock:
            self._elapsed = time.perf_counter() - self._start_time
            if self._status != STATUS_STOPPED:
                self._status = STATUS_TIMEOUT if timeout_expired else STATUS_COMPLETED
            self.activity_logger.log_event("Supervisor", "END", f"Stav={self._status}, nalezeno={self._channels['found_count'].value}")
        self._finished.set()

    def pause(self) -> bool:
        """Pozastaví všechny výpočetní procesy."""
        with self._lock:
            if self._status != STATUS_RUNNING:
                return False
            self._channels["run_event"].clear()
            self._status = STATUS_PAUSED
        self.activity_logger.log_event("Coordinator", "PAUSE", "Výpočet pozastaven.")
        return True

    def resume(self) -> bool:
        """Obnoví pozastavený výpočet."""
        with self._lock:
            if self._status != STATUS_PAUSED:
                return False
            self._status = STATUS_RUNNING
            self._channels["run_event"].set()
        self.activity_logger.log_event("Coordinator", "RESUME", "Výpočet obnoven.")
        return True

    def stop(self) -> bool:
        """Okamžitě a čistě ukončí výpočet i všechny procesy."""
        with self._lock:
            if self._status not in (STATUS_RUNNING, STATUS_PAUSED):
                return False
            self._status = STATUS_STOPPED
            self._channels["stop_event"].set()
            self._channels["run_event"].set()
        self._finished.wait(timeout=5.0)
        for worker in self._workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1.0)
        return True

    def wait_until_finished(self, timeout=None) -> bool:
        """Počká na dokončení probíhajícího výpočtu."""
        return self._finished.wait(timeout=timeout)

    def get_status(self) -> dict:
        """Vrátí přehled stavu výpočtu i činnosti jednotlivých pracovníků."""
        with self._lock:
            elapsed = time.perf_counter() - self._start_time if self._status in (STATUS_RUNNING, STATUS_PAUSED) else self._elapsed
            status_code = self._status
            stored_count = len(self._schedules)
            message = self._message
        workers = []
        found_total = self._channels["found_count"].value if self._channels is not None else 0
        if self._channels is not None:
            for index in range(self._worker_count):
                workers.append({
                    "name": f"Worker-{index + 1}",
                    "pid": self._channels["pids"][index],
                    "state": WORKER_LABELS.get(self._channels["states"][index], "?"),
                    "found": self._channels["found_per_worker"][index],
                })
        return {
            "status": status_code,
            "elapsed": elapsed,
            "found": found_total,
            "stored": stored_count,
            "message": message,
            "workers": workers,
        }

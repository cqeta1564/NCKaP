"""Fyzicky paralelní výpočet přes multiprocessing: WorkerProcess a ParallelCoordinator."""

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
    """Samostatný OS proces, který si bere prefixy z fronty a hledá rozpisy."""

    def __init__(self, worker_index: int, scenario: HospitalScenario, start_slot: int,
                 mode: str, limit_count, max_stored: int, task_queue, result_queue,
                 run_event, stop_event, found_count, stored_count, states, found_per_worker, pids, logger):
        """Uloží odkazy na scénář, sdílené fronty, události, počítadla a logger."""
        super().__init__(name=f"Worker-{worker_index + 1}")
        self._index = worker_index
        self._scenario = scenario
        self._start_slot = start_slot
        self._mode = mode
        self._limit = limit_count
        self._max_stored = max_stored
        self._task_queue = task_queue
        self._result_queue = result_queue
        self._run_event = run_event
        self._stop_event = stop_event
        self._found_count = found_count
        self._stored_count = stored_count
        self._states = states
        self._found_per_worker = found_per_worker
        self._pids = pids
        self._logger = logger

    def _wait_if_paused(self):
        """Pokud je aktivní pauza, uspí proces pomocí Event.wait() bez zátěže CPU."""
        if not self._run_event.is_set() and not self._stop_event.is_set():
            self._states[self._index] = 2
            self._logger.log_event(self.name, "PAUSED", "Proces pozastaven.")
            self._run_event.wait()
            if not self._stop_event.is_set():
                self._states[self._index] = 1
                self._logger.log_event(self.name, "RESUMED", "Proces obnoven.")

    def _record_solution(self, valid_assignments: list):
        """Pod zámkem přičte nalezený rozpis a případně ho pošle do result_queue."""
        should_enqueue = False
        with self._found_count.get_lock():
            if self._mode == MODE_LIMIT and self._found_count.value >= self._limit:
                self._stop_event.set()
                return
            self._found_count.value += 1
            if self._stored_count.value < self._max_stored:
                self._stored_count.value += 1
                should_enqueue = True
            if self._mode == MODE_LIMIT and self._found_count.value >= self._limit:
                self._stop_event.set()
        self._found_per_worker[self._index] += 1
        if should_enqueue:
            self._result_queue.put(tuple(valid_assignments))

    def _should_stop(self) -> bool:
        """Zkontroluje pauzu a vrátí True, pokud má proces okamžitě skončit."""
        self._wait_if_paused()
        return self._stop_event.is_set()

    def run(self):
        """Hlavní smyčka procesu: bere úlohy z fronty, dokud nedostane None nebo stop."""
        self._pids[self._index] = os.getpid()
        self._logger.log_event(self.name, "START", "Výpočetní proces spuštěn.")
        try:
            solver = SequentialSolver(self._scenario)
            while not self._stop_event.is_set():
                self._wait_if_paused()
                try:
                    task = self._task_queue.get(timeout=0.05)
                except Empty:
                    continue
                if task is None or self._stop_event.is_set():
                    break
                self._states[self._index] = 1
                self._logger.log_event(self.name, "TASK", f"Úloha č. {task[0]}")
                solver.search_from_prefix(task[1], self._start_slot, self._record_solution, self._should_stop)
        finally:
            self._states[self._index] = 3
            self._logger.log_event(self.name, "EXIT", f"Nalezeno: {self._found_per_worker[self._index]}")


class ParallelCoordinator:
    """Řídí spouštění, pauzu, obnovení, timeout, zastavení a stav všech procesů."""

    def __init__(self, log_directory: str = "logs"):
        """Připraví koordinátor v klidovém stavu IDLE (nic nespouští automaticky)."""
        self._log_directory = log_directory
        self._lock = threading.Lock()
        self._status = STATUS_IDLE
        self.scenario = None
        self._worker_count = 2
        self._mode = MODE_UNLIMITED
        self._limit_count = 10
        self._timeout_seconds = 15.0
        self._max_stored = 100
        self._workers = []
        self._task_queue = None
        self._result_queue = None
        self._run_event = None
        self._stop_event = None
        self._found_count = None
        self._states = None
        self._found_per_worker = None
        self._pids = None
        self._finished = threading.Event()
        self._finished.set()
        self._schedules = []
        self._start_time = 0.0
        self._elapsed = 0.0
        self._message = ""
        self.activity_logger = None

    def configure(self, scenario: HospitalScenario, worker_count: int = 2, mode: str = MODE_UNLIMITED,
                  limit_count: int = 10, timeout_seconds: float = 15.0, max_stored: int = 100):
        """Uloží scénář a parametry běhu před spuštěním."""
        if worker_count < 1 or mode not in ALLOWED_MODES or (mode == MODE_LIMIT and limit_count < 1):
            raise ValueError("Neplatné nastavení výpočtu.")
        with self._lock:
            self.scenario = scenario
            self._worker_count = worker_count
            self._mode = mode
            self._limit_count = limit_count
            self._timeout_seconds = float(timeout_seconds)
            self._max_stored = max_stored

    def is_active(self) -> bool:
        """Vrátí True, pokud výpočet právě běží nebo je pozastaven."""
        with self._lock:
            return self._status == STATUS_RUNNING or self._status == STATUS_PAUSED

    def get_collected_schedules(self) -> list:
        """Vrátí kopii seznamu dosud nalezených rozpisů."""
        with self._lock:
            return list(self._schedules)

    def start(self) -> bool:
        """Rozdělí úlohu na prefixy a nastartuje paralelní procesy na pozadí."""
        with self._lock:
            if self.scenario is None or self._status == STATUS_RUNNING or self._status == STATUS_PAUSED:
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

            self._task_queue = multiprocessing.Queue()
            self._result_queue = multiprocessing.Queue()
            for index in range(len(prefixes)):
                self._task_queue.put((index + 1, prefixes[index]))
            for unused_index in range(self._worker_count):
                self._task_queue.put(None)

            self._run_event = multiprocessing.Event()
            self._run_event.set()
            self._stop_event = multiprocessing.Event()
            self._found_count = multiprocessing.Value("q", 0)
            stored_count = multiprocessing.Value("i", 0)
            self._states = multiprocessing.Array("i", [0] * self._worker_count)
            self._found_per_worker = multiprocessing.Array("q", [0] * self._worker_count)
            self._pids = multiprocessing.Array("i", [0] * self._worker_count)

            storage_limit = min(self._max_stored, self._limit_count) if self._mode == MODE_LIMIT else self._max_stored
            self._workers = []
            for index in range(self._worker_count):
                worker = WorkerProcess(
                    index, self.scenario, start_slot, self._mode, self._limit_count, storage_limit,
                    self._task_queue, self._result_queue, self._run_event, self._stop_event,
                    self._found_count, stored_count, self._states, self._found_per_worker, self._pids,
                    self.activity_logger,
                )
                worker.start()
                self._workers.append(worker)

            self._finished.clear()
            self._status = STATUS_RUNNING
            threading.Thread(target=self._supervise, daemon=True).start()
            return True

    def _drain_results(self):
        """Přesune hotové rozpisy z result_queue do paměti koordinátoru."""
        while True:
            try:
                raw = self._result_queue.get_nowait()
            except (Empty, OSError):
                break
            with self._lock:
                self._schedules.append(Schedule(list(raw)))

    def _any_worker_alive(self) -> bool:
        """Zjistí, zda ještě běží alespoň jeden výpočetní proces."""
        for worker in self._workers:
            if worker.is_alive():
                return True
        return False

    def _supervise(self):
        """Vlákno na pozadí: průběžně vybírá výsledky, hlídá timeout a uklízí procesy."""
        timeout_expired = False
        while self._any_worker_alive():
            self._drain_results()
            if self._mode == MODE_TIMEOUT and self._status == STATUS_RUNNING and not timeout_expired:
                if time.perf_counter() - self._start_time >= self._timeout_seconds:
                    timeout_expired = True
                    self._stop_event.set()
                    self._run_event.set()
            time.sleep(0.02)

        self._drain_results()
        for worker in self._workers:
            worker.join(timeout=2.0)
        self._drain_results()
        for current_queue in (self._task_queue, self._result_queue):
            while True:
                try:
                    current_queue.get_nowait()
                except (Empty, OSError):
                    break
            current_queue.close()
            current_queue.join_thread()

        with self._lock:
            self._elapsed = time.perf_counter() - self._start_time
            if self._status != STATUS_STOPPED:
                self._status = STATUS_TIMEOUT if timeout_expired else STATUS_COMPLETED
            self.activity_logger.log_event("Supervisor", "END", f"Stav={self._status}, nalezeno={self._found_count.value}")
        self._finished.set()

    def pause(self) -> bool:
        """Pozastaví všechny výpočetní procesy."""
        with self._lock:
            if self._status != STATUS_RUNNING:
                return False
            self._run_event.clear()
            self._status = STATUS_PAUSED
        self.activity_logger.log_event("Coordinator", "PAUSE", "Výpočet pozastaven.")
        return True

    def resume(self) -> bool:
        """Obnoví pozastavený výpočet."""
        with self._lock:
            if self._status != STATUS_PAUSED:
                return False
            self._status = STATUS_RUNNING
            self._run_event.set()
        self.activity_logger.log_event("Coordinator", "RESUME", "Výpočet obnoven.")
        return True

    def stop(self) -> bool:
        """Okamžitě a čistě ukončí výpočet i všechny procesy."""
        with self._lock:
            if self._status != STATUS_RUNNING and self._status != STATUS_PAUSED:
                return False
            self._status = STATUS_STOPPED
            self._stop_event.set()
            self._run_event.set()
        self._finished.wait(timeout=5.0)
        for worker in self._workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1.0)
        return True

    def wait_until_finished(self, timeout=None) -> bool:
        """Počká na dokončení výpočtu (využíváno v testech)."""
        return self._finished.wait(timeout=timeout)

    def get_status(self) -> dict:
        """Vrátí slovník s celkovým stavem i stavem každého pracovního procesu."""
        with self._lock:
            if self._status == STATUS_RUNNING or self._status == STATUS_PAUSED:
                elapsed = time.perf_counter() - self._start_time
            else:
                elapsed = self._elapsed
            status_code = self._status
            stored_count = len(self._schedules)
            message = self._message

        workers = []
        found_total = self._found_count.value if self._found_count is not None else 0
        if self._states is not None:
            for index in range(self._worker_count):
                workers.append({
                    "name": f"Worker-{index + 1}",
                    "pid": self._pids[index],
                    "state": WORKER_LABELS.get(self._states[index], "?"),
                    "found": self._found_per_worker[index],
                })
        return {
            "status": status_code,
            "elapsed": elapsed,
            "found": found_total,
            "stored": stored_count,
            "message": message,
            "workers": workers,
        }

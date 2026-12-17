"""Fyzicky paralelní výpočet (multiprocessing): WorkerProcess a ParallelCoordinator."""

import multiprocessing
import os
from queue import Empty
import threading
import time

from src.model import HospitalScenario
from src.solver import backtrack, build_allowed_doctors, check_feasibility, count_shifts, generate_prefixes
from src.storage import ActivityLogger

MODE_UNLIMITED = "UNLIMITED"
MODE_LIMIT = "LIMIT"
MODE_TIMEOUT = "TIMEOUT"
WORKER_LABELS = {0: "ČEKÁ", 1: "PRACUJE", 2: "POZASTAVEN", 3: "DOKONČEN"}


class WorkerProcess(multiprocessing.Process):
    """Výpočetní proces, který odebírá disjunktní prefixy z fronty a hledá rozpisy."""

    def __init__(self, worker_index: int, scenario: HospitalScenario, allowed_per_slot: list, start_slot: int,
                 mode: str, limit_count: int, max_stored: int, task_queue, result_queue,
                 run_event, stop_event, found_count, stored_count, states, pids, logger):
        """Uloží sdílené fronty, události, počítadla a logger."""
        super().__init__(name=f"Worker-{worker_index + 1}")
        self._index = worker_index
        self._scenario = scenario
        self._allowed = allowed_per_slot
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
        self._pids = pids
        self._logger = logger

    def _should_stop(self) -> bool:
        """Obslouží pauzu přes Event.wait() (0 % CPU) a vrátí True při zastavení."""
        if not self._run_event.is_set() and not self._stop_event.is_set():
            self._states[self._index] = 2
            self._logger.log_event(self.name, "PAUSED", "Pozastaven.")
            self._run_event.wait()
            if not self._stop_event.is_set():
                self._states[self._index] = 1
                self._logger.log_event(self.name, "RESUMED", "Obnoven.")
        return self._stop_event.is_set()

    def _save_solution(self, schedule: tuple):
        """Pod zámkem započítá nalezený rozpis a případně ho pošle do result_queue."""
        enqueue = False
        with self._found_count.get_lock():
            if self._mode == MODE_LIMIT and self._found_count.value >= self._limit:
                self._stop_event.set()
                return
            self._found_count.value += 1
            if self._stored_count.value < self._max_stored:
                self._stored_count.value += 1
                enqueue = True
            if self._mode == MODE_LIMIT and self._found_count.value >= self._limit:
                self._stop_event.set()
        if enqueue:
            self._result_queue.put(schedule)

    def run(self):
        """Hlavní smyčka procesu: bere úlohy z fronty, dokud nepřijde None nebo stop."""
        self._pids[self._index] = os.getpid()
        self._logger.log_event(self.name, "START", "Proces spuštěn.")
        try:
            while not self._should_stop():
                try:
                    task = self._task_queue.get(timeout=0.05)
                except Empty:
                    continue
                if task is None or self._stop_event.is_set():
                    break
                self._states[self._index] = 1
                assignments = list(task)
                counts = count_shifts(assignments, len(self._scenario.doctors))
                backtrack(self._scenario, self._allowed, self._start_slot, assignments, counts, self._save_solution, self._should_stop)
        finally:
            self._states[self._index] = 3
            self._logger.log_event(self.name, "EXIT", "Proces ukončen.")


class ParallelCoordinator:
    """Řídí spouštění, pauzu, obnovení, timeout, zastavení a stav paralelních procesů."""

    def __init__(self, log_directory: str = "logs"):
        """Připraví koordinátor v klidovém stavu IDLE bez automatického startu."""
        self._log_directory = log_directory
        self._lock = threading.Lock()
        self.status = "IDLE"
        self.scenario = None
        self.schedules = []
        self.message = ""
        self.activity_logger = None
        self._workers = []
        self._worker_count = 0
        self._mode = MODE_UNLIMITED
        self._timeout = 15.0
        self._start_time = 0.0
        self._elapsed = 0.0
        self._task_queue = None
        self._result_queue = None
        self._run_event = None
        self._stop_event = None
        self._found_count = None
        self._states = None
        self._pids = None
        self._finished = threading.Event()
        self._finished.set()

    def is_active(self) -> bool:
        """Vrátí True, pokud výpočet běží nebo je pozastaven."""
        return self.status == "RUNNING" or self.status == "PAUSED"

    def start(self, scenario: HospitalScenario, worker_count: int = 2, mode: str = MODE_UNLIMITED,
              limit_count: int = 10, timeout_seconds: float = 15.0, max_stored: int = 50) -> bool:
        """Rozdělí stavový prostor na prefixy a spustí výpočetní procesy na pozadí."""
        if self.is_active():
            return False
        self.scenario = scenario
        self._worker_count = worker_count
        self._mode = mode
        self._timeout = float(timeout_seconds)
        self.schedules = []
        self._found_count = None
        self._states = None
        self._elapsed = 0.0
        self._start_time = time.perf_counter()

        log_path = os.path.join(self._log_directory, f"activity_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log")
        self.activity_logger = ActivityLogger(log_path, multiprocessing.Lock())
        self.activity_logger.log_event("Coordinator", "INIT", f"{scenario.hospital_name} ({mode})")

        allowed = build_allowed_doctors(scenario)
        feasible, self.message = check_feasibility(scenario, allowed)
        if not feasible:
            self.status = "INFEASIBLE"
            self._finished.set()
            self.activity_logger.log_event("Coordinator", "INFEASIBLE", self.message)
            return True

        prefixes, start_slot = generate_prefixes(scenario, allowed, max(worker_count * 4, 8))
        if len(prefixes) == 0:
            self.status = "COMPLETED"
            self._finished.set()
            return True

        self._task_queue = multiprocessing.Queue()
        self._result_queue = multiprocessing.Queue()
        for prefix in prefixes:
            self._task_queue.put(prefix)
        for unused_index in range(worker_count):
            self._task_queue.put(None)

        self._run_event = multiprocessing.Event()
        self._run_event.set()
        self._stop_event = multiprocessing.Event()
        self._found_count = multiprocessing.Value("q", 0)
        stored_count = multiprocessing.Value("i", 0)
        self._states = multiprocessing.Array("i", [0] * worker_count)
        self._pids = multiprocessing.Array("i", [0] * worker_count)

        storage_limit = min(max_stored, limit_count) if mode == MODE_LIMIT else max_stored
        self._workers = []
        for index in range(worker_count):
            worker = WorkerProcess(
                index, scenario, allowed, start_slot, mode, limit_count, storage_limit,
                self._task_queue, self._result_queue, self._run_event, self._stop_event,
                self._found_count, stored_count, self._states, self._pids, self.activity_logger,
            )
            worker.start()
            self._workers.append(worker)

        self.status = "RUNNING"
        self._finished.clear()
        threading.Thread(target=self._supervise, daemon=True).start()
        return True

    def _drain_results(self):
        """Odebere dostupné nalezené rozpisy z výstupní fronty."""
        while True:
            try:
                schedule = self._result_queue.get_nowait()
            except (Empty, OSError):
                break
            with self._lock:
                self.schedules.append(schedule)

    def _supervise(self):
        """Vlákno hlídající sběr výsledků, TIMEOUT a čisté ukončení všech procesů."""
        timeout_expired = False
        while True:
            self._drain_results()
            alive = False
            for worker in self._workers:
                if worker.is_alive():
                    alive = True
            if not alive:
                break
            if self._mode == MODE_TIMEOUT and self.status == "RUNNING" and time.perf_counter() - self._start_time >= self._timeout:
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

        self._elapsed = time.perf_counter() - self._start_time
        if self.status != "STOPPED":
            self.status = "TIMEOUT" if timeout_expired else "COMPLETED"
        self.activity_logger.log_event("Supervisor", "END", f"Stav={self.status}, nalezeno={self._found_count.value}")
        self._finished.set()

    def pause(self) -> bool:
        """Pozastaví všechny výpočetní procesy."""
        if self.status != "RUNNING":
            return False
        self._run_event.clear()
        self.status = "PAUSED"
        return True

    def resume(self) -> bool:
        """Obnoví pozastavený výpočet."""
        if self.status != "PAUSED":
            return False
        self.status = "RUNNING"
        self._run_event.set()
        return True

    def stop(self) -> bool:
        """Okamžitě a čistě ukončí výpočet i všechny procesy."""
        if not self.is_active():
            return False
        self.status = "STOPPED"
        self._stop_event.set()
        self._run_event.set()
        self._finished.wait(timeout=5.0)
        for worker in self._workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1.0)
        return True

    def wait(self, timeout=None) -> bool:
        """Počká na dokončení běžícího výpočtu."""
        return self._finished.wait(timeout=timeout)

    def get_status(self) -> dict:
        """Vrátí přehled stavu výpočtu i každého pracovního procesu."""
        elapsed = time.perf_counter() - self._start_time if self.is_active() else self._elapsed
        found = self._found_count.value if self._found_count is not None else 0
        workers = []
        if self._states is not None:
            for index in range(self._worker_count):
                workers.append((f"Worker-{index + 1}", self._pids[index], WORKER_LABELS.get(self._states[index], "?")))
        return {"status": self.status, "elapsed": elapsed, "found": found, "stored": len(self.schedules), "workers": workers}

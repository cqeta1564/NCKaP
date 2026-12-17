"""Paralelní výpočet (multiprocessing), crash-safe log (flush) a zámek lock.dat."""

import datetime
import multiprocessing
import os
from queue import Empty
import threading
import time

from src.model import HospitalScenario
from src.solver import backtrack, count_shifts, generate_prefixes, prepare_allowed_and_check

WORKER_LABELS = {0: "ČEKÁ", 1: "PRACUJE", 2: "POZASTAVEN", 3: "DOKONČEN"}


class ActivityLogger:
    """Zapisuje události procesů na disk pod zámkem s okamžitým flush()."""

    def __init__(self, log_path: str, lock):
        """Uloží cestu k logu a vytvoří jeho složku."""
        self.log_path = log_path
        self._lock = lock
        folder = os.path.dirname(os.path.abspath(log_path))
        if len(folder) > 0 and not os.path.isdir(folder):
            os.mkdir(folder)

    def log(self, actor: str, message: str):
        """Zapíše jeden řádek s časem a PID a okamžitě vyprázdní buffer na disk."""
        timestamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        with self._lock:
            with open(self.log_path, "a", encoding="utf-8") as log_file:
                log_file.write(f"{timestamp} | PID={os.getpid()} | {actor} | {message}\n")
                log_file.flush()

    def read_last(self, max_lines: int = 20) -> list:
        """Vrátí posledních max_lines řádků z logovacího souboru."""
        if not os.path.isfile(self.log_path):
            return []
        with open(self.log_path, "r", encoding="utf-8") as log_file:
            return log_file.read().splitlines()[-max_lines:]


class InstanceLock:
    """Binární zámek lock.dat (0x00 volno / 0xFF zamčeno) proti dvojímu spuštění."""

    def __init__(self, lock_path: str = "lock.dat"):
        """Uloží cestu k souboru zámku."""
        self.lock_path = lock_path
        self._acquired = False

    def acquire(self, force_unlock: bool = False) -> bool:
        """Zamkne soubor bajtem 0xFF, pokud je odemčený (nebo při force_unlock)."""
        if not os.path.isfile(self.lock_path) or force_unlock:
            self._write(b"\x00")
        with open(self.lock_path, "rb") as lock_file:
            if lock_file.read(1) == b"\xFF":
                return False
        self._write(b"\xFF")
        self._acquired = True
        return True

    def release(self):
        """Uvolní zámek přepsáním bajtu zpět na 0x00."""
        if self._acquired:
            self._write(b"\x00")
            self._acquired = False

    def _write(self, byte_value: bytes):
        """Zapíše jeden bajt na disk a zavolá flush()."""
        with open(self.lock_path, "wb") as lock_file:
            lock_file.write(byte_value)
            lock_file.flush()


class Worker(multiprocessing.Process):
    """Samostatný OS proces odebírající prefixové úlohy z fronty."""

    def __init__(self, index: int, scenario: HospitalScenario, allowed: list, start_slot: int,
                 mode: str, limit_count: int, max_stored: int, task_queue, result_queue,
                 run_event, stop_event, found_count, states, logger):
        """Uloží sdílené fronty, události, počítadlo a logger."""
        super().__init__(name=f"Worker-{index + 1}")
        self._index = index
        self._scenario = scenario
        self._allowed = allowed
        self._start_slot = start_slot
        self._mode = mode
        self._limit = limit_count
        self._max_stored = max_stored
        self._task_queue = task_queue
        self._result_queue = result_queue
        self._run_event = run_event
        self._stop_event = stop_event
        self._found_count = found_count
        self._states = states
        self._logger = logger

    def _should_stop(self) -> bool:
        """Při pauze uspí proces přes Event.wait() (0 % CPU) a vrátí True při zastavení."""
        if not self._run_event.is_set() and not self._stop_event.is_set():
            self._states[self._index] = 2
            self._logger.log(self.name, "PAUSED")
            self._run_event.wait()
            if not self._stop_event.is_set():
                self._states[self._index] = 1
                self._logger.log(self.name, "RESUMED")
        return self._stop_event.is_set()

    def _save_solution(self, schedule: tuple):
        """Pod zámkem přičte nalezený rozpis a odešle jej do výstupní fronty."""
        with self._found_count.get_lock():
            if self._mode == "LIMIT" and self._found_count.value >= self._limit:
                self._stop_event.set()
                return
            self._found_count.value += 1
            total = self._found_count.value
            if self._mode == "LIMIT" and total >= self._limit:
                self._stop_event.set()
        if total <= self._max_stored:
            self._result_queue.put(schedule)

    def run(self):
        """Přebírá prefixy z fronty až po ukončovací token None."""
        self._logger.log(self.name, "START")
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
                backtrack(self._scenario, self._allowed, self._start_slot, assignments, count_shifts(assignments, len(self._scenario.doctors)), self._save_solution, self._should_stop)
        finally:
            self._states[self._index] = 3
            self._logger.log(self.name, "EXIT")


class ParallelEngine:
    """Řídí paralelní procesy, pauzu, obnovení, timeout a sběr rozpisů."""

    def __init__(self, log_directory: str = "logs"):
        """Připraví engine v klidovém stavu IDLE."""
        self._log_directory = log_directory
        self.status = "IDLE"
        self.scenario = None
        self.schedules = []
        self.message = ""
        self.logger = None
        self._workers = []
        self._found_count = None
        self._states = None
        self._start_time = 0.0
        self._elapsed = 0.0
        self._finished = threading.Event()
        self._finished.set()

    def is_active(self) -> bool:
        """Vrátí True, pokud výpočet běží nebo je pozastaven."""
        return self.status in ("RUNNING", "PAUSED")

    def start(self, scenario: HospitalScenario, worker_count: int = 2, mode: str = "UNLIMITED",
              limit_count: int = 10, timeout_seconds: float = 15.0, max_stored: int = 50) -> bool:
        """Spustí paralelní hledání rozpisů na pozadí."""
        if self.is_active():
            return False
        self.scenario = scenario
        self._mode = mode
        self._timeout = float(timeout_seconds)
        self.schedules = []
        self._found_count = None
        self._states = None
        self._elapsed = 0.0
        self._start_time = time.perf_counter()
        self.logger = ActivityLogger(os.path.join(self._log_directory, f"activity_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log"), multiprocessing.Lock())
        self.logger.log("Coordinator", f"INIT {scenario.hospital_name} ({mode})")

        allowed, self.message = prepare_allowed_and_check(scenario)
        if len(allowed) == 0:
            self.status = "INFEASIBLE"
            self._finished.set()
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
        self._states = multiprocessing.Array("i", [0] * worker_count)
        self._workers = []
        storage = min(max_stored, limit_count) if mode == "LIMIT" else max_stored
        for index in range(worker_count):
            worker = Worker(index, scenario, allowed, start_slot, mode, limit_count, storage, self._task_queue, self._result_queue, self._run_event, self._stop_event, self._found_count, self._states, self.logger)
            worker.start()
            self._workers.append(worker)
        self.status = "RUNNING"
        self._finished.clear()
        threading.Thread(target=self._supervise, daemon=True).start()
        return True

    def _drain(self):
        """Odebere nalezené rozpisy z result_queue do seznamu schedules."""
        while True:
            try:
                self.schedules.append(self._result_queue.get_nowait())
            except (Empty, OSError):
                break

    def _supervise(self):
        """Hlídá sběr výsledků, TIMEOUT a čisté ukončení všech procesů."""
        timeout_expired = False
        while True:
            self._drain()
            alive = False
            for worker in self._workers:
                if worker.is_alive():
                    alive = True
            if not alive:
                break
            if self._mode == "TIMEOUT" and self.status == "RUNNING" and time.perf_counter() - self._start_time >= self._timeout:
                timeout_expired = True
                self._stop_event.set()
                self._run_event.set()
            time.sleep(0.02)
        self._drain()
        for worker in self._workers:
            worker.join(timeout=2.0)
        self._drain()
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
        self.logger.log("Supervisor", f"END {self.status}, nalezeno={self._found_count.value}")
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
        """Vrátí přehled stavu výpočtu i každého procesu."""
        elapsed = time.perf_counter() - self._start_time if self.is_active() else self._elapsed
        found = self._found_count.value if self._found_count is not None else 0
        workers = []
        if self._states is not None:
            for index in range(len(self._workers)):
                workers.append((self._workers[index].name, self._workers[index].pid, WORKER_LABELS.get(self._states[index], "?")))
        return {"status": self.status, "elapsed": elapsed, "found": found, "stored": len(self.schedules), "workers": workers}

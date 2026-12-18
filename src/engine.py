"""Paralelní výpočet (multiprocessing), crash-safe log (flush) a zámek lock.dat."""

import datetime
import multiprocessing
import os
from queue import Empty
import threading
import time

from src.model import HospitalScenario
from src.solver import backtrack, count_shifts, generate_prefixes, prepare_allowed

WORKER_LABELS = {0: "ČEKÁ", 1: "PRACUJE", 2: "POZASTAVEN", 3: "DOKONČEN"}


def log_event(log_path: str, lock, actor: str, message: str):
    """Zapíše čas, PID a událost do logu pod zámkem s okamžitým flush()."""
    timestamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
    with lock:
        with open(log_path, "a", encoding="utf-8") as log_file:
            log_file.write(f"{timestamp} | PID={os.getpid()} | {actor} | {message}\n")
            log_file.flush()


def read_log_lines(log_path: str, max_lines: int = 20) -> list:
    """Načte posledních max_lines řádků z logovacího souboru."""
    if not log_path or not os.path.isfile(log_path):
        return []
    with open(log_path, "r", encoding="utf-8") as log_file:
        return log_file.read().splitlines()[-max_lines:]


def acquire_file_lock(lock_path: str, force_unlock: bool = False) -> bool:
    """Zamkne binární soubor lock.dat (0x00 volno / 0xFF zamčeno)."""
    if os.path.isfile(lock_path) and not force_unlock:
        with open(lock_path, "rb") as lock_file:
            if lock_file.read(1) == b"\xFF":
                return False
    with open(lock_path, "wb") as lock_file:
        lock_file.write(b"\xFF")
        lock_file.flush()
    return True


def release_file_lock(lock_path: str):
    """Odemkne binární souborový zámek zápisem bajtu 0x00 a flush()."""
    with open(lock_path, "wb") as lock_file:
        lock_file.write(b"\x00")
        lock_file.flush()


def drain_queue(source_queue, target_list=None):
    """Neblokujícím čtením vyprázdní frontu a položky případně uloží do target_list."""
    while True:
        try:
            item = source_queue.get_nowait()
            if target_list is not None:
                target_list.append(item)
        except (Empty, OSError):
            break


class Worker(multiprocessing.Process):
    """Samostatný OS proces přebírající disjunktní prefixy z fronty."""

    def __init__(self, index: int, job: dict, shared: dict):
        """Uloží index pracovníka, úlohu a sdílené synchronizační objekty."""
        super().__init__(name=f"Worker-{index + 1}")
        self._index = index
        self._job = job
        self._shared = shared

    def _should_stop(self) -> bool:
        """Při pauze uspí proces přes Event.wait() (0 % CPU) a vrátí True při zastavení."""
        if not self._shared["run"].is_set() and not self._shared["stop"].is_set():
            self._shared["states"][self._index] = 2
            log_event(self._job["log_path"], self._shared["log_lock"], self.name, "PAUSED")
            self._shared["run"].wait()
            if not self._shared["stop"].is_set():
                self._shared["states"][self._index] = 1
                log_event(self._job["log_path"], self._shared["log_lock"], self.name, "RESUMED")
        return self._shared["stop"].is_set()

    def _save_solution(self, schedule: tuple):
        """Pod zámkem přičte nalezený rozpis a prvních max_stored vloží do fronty."""
        with self._shared["found"].get_lock():
            if self._job["mode"] == "LIMIT" and self._shared["found"].value >= self._job["limit"]:
                self._shared["stop"].set()
                return
            self._shared["found"].value += 1
            total = self._shared["found"].value
            if self._job["mode"] == "LIMIT" and total >= self._job["limit"]:
                self._shared["stop"].set()
        if total <= self._job["max_stored"]:
            self._shared["results"].put(schedule)

    def run(self):
        """Hlavní smyčka procesu: bere prefixy z fronty až po token None."""
        scenario = self._job["scenario"]
        log_event(self._job["log_path"], self._shared["log_lock"], self.name, "START")
        try:
            while not self._should_stop():
                try:
                    task = self._shared["tasks"].get(timeout=0.05)
                except Empty:
                    continue
                if task is None or self._shared["stop"].is_set():
                    break
                self._shared["states"][self._index] = 1
                assignments = list(task)
                backtrack(scenario, self._job["allowed"], self._job["start_slot"], assignments, count_shifts(assignments, len(scenario.doctors)), self._save_solution, self._should_stop)
        finally:
            self._shared["states"][self._index] = 3
            log_event(self._job["log_path"], self._shared["log_lock"], self.name, "EXIT")


class ParallelEngine:
    """Řídí paralelní procesy, pauzu, obnovení, timeout a sběr výsledků."""

    def __init__(self, log_directory: str = "logs"):
        """Připraví engine ve stavu IDLE bez automatického startu."""
        self._log_directory = log_directory
        self.status = "IDLE"
        self.scenario = None
        self.schedules = []
        self.message = ""
        self.log_path = None
        self._workers = []
        self._shared = {}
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
        if not os.path.isdir(self._log_directory):
            os.mkdir(self._log_directory)
        self.scenario = scenario
        self._mode = mode
        self._timeout = float(timeout_seconds)
        self.schedules = []
        self._shared = {}
        self._elapsed = 0.0
        self._start_time = time.perf_counter()
        self.log_path = os.path.join(self._log_directory, f"activity_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log")
        log_lock = multiprocessing.Lock()
        log_event(self.log_path, log_lock, "Coordinator", f"INIT {scenario.hospital_name} ({mode})")

        allowed, self.message = prepare_allowed(scenario)
        prefixes, start_slot = generate_prefixes(scenario, allowed, max(worker_count * 4, 8)) if allowed else ([], 0)
        if not allowed or not prefixes:
            self.status = "INFEASIBLE" if not allowed else "COMPLETED"
            self._finished.set()
            return True

        run_event = multiprocessing.Event()
        run_event.set()
        self._shared = {
            "tasks": multiprocessing.Queue(), "results": multiprocessing.Queue(), "run": run_event,
            "stop": multiprocessing.Event(), "found": multiprocessing.Value("q", 0),
            "states": multiprocessing.Array("i", [0] * worker_count), "log_lock": log_lock,
        }
        for task in prefixes + [None] * worker_count:
            self._shared["tasks"].put(task)
        job = {"scenario": scenario, "allowed": allowed, "start_slot": start_slot, "mode": mode, "limit": limit_count, "max_stored": min(max_stored, limit_count) if mode == "LIMIT" else max_stored, "log_path": self.log_path}
        self._workers = []
        for index in range(worker_count):
            worker = Worker(index, job, self._shared)
            worker.start()
            self._workers.append(worker)
        self.status = "RUNNING"
        self._finished.clear()
        threading.Thread(target=self._supervise, daemon=True).start()
        return True

    def _supervise(self):
        """Hlídá sběr výsledků, TIMEOUT a čisté ukončení všech procesů."""
        timeout_expired = False
        while True:
            drain_queue(self._shared["results"], self.schedules)
            alive = False
            for worker in self._workers:
                if worker.is_alive():
                    alive = True
            if not alive:
                break
            if self._mode == "TIMEOUT" and self.status == "RUNNING" and time.perf_counter() - self._start_time >= self._timeout:
                timeout_expired = True
                self._shared["stop"].set()
                self._shared["run"].set()
            time.sleep(0.02)
        for worker in self._workers:
            worker.join(timeout=2.0)
        drain_queue(self._shared["results"], self.schedules)
        for key in ("tasks", "results"):
            drain_queue(self._shared[key])
            self._shared[key].close()
            self._shared[key].join_thread()
        self._elapsed = time.perf_counter() - self._start_time
        if self.status != "STOPPED":
            self.status = "TIMEOUT" if timeout_expired else "COMPLETED"
        log_event(self.log_path, self._shared["log_lock"], "Supervisor", f"END {self.status}, nalezeno={self._shared['found'].value}")
        self._finished.set()

    def pause(self) -> bool:
        """Pozastaví všechny výpočetní procesy."""
        if self.status != "RUNNING":
            return False
        self._shared["run"].clear()
        self.status = "PAUSED"
        return True

    def resume(self) -> bool:
        """Obnoví pozastavený výpočet."""
        if self.status != "PAUSED":
            return False
        self.status = "RUNNING"
        self._shared["run"].set()
        return True

    def stop(self) -> bool:
        """Okamžitě a čistě ukončí výpočet i všechny procesy."""
        if not self.is_active():
            return False
        self.status = "STOPPED"
        self._shared["stop"].set()
        self._shared["run"].set()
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
        found = self._shared["found"].value if "found" in self._shared else 0
        workers = []
        if "states" in self._shared:
            for index in range(len(self._workers)):
                workers.append((self._workers[index].name, self._workers[index].pid, WORKER_LABELS.get(self._shared["states"][index], "?")))
        return {"status": self.status, "elapsed": elapsed, "found": found, "stored": len(self.schedules), "workers": workers}

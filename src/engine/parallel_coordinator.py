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
        """
        Inicializuje koordinátor v klidovém stavu bez automatického spuštění výpočtu.

        :param log_directory: Cesta ke složce pro ukládání crash-safe logů činnosti.
        """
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
        self._task_queue = None
        self._result_queue = None
        self._run_event = None
        self._stop_event = None
        self._found_count = None
        self._stored_count = None
        self._completed_tasks_count = None
        self._worker_states = None
        self._worker_current_task = None
        self._worker_visited_nodes = None
        self._worker_found_schedules = None
        self._worker_pids = None

        self._supervisor_thread = None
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
        """
        Vrátí logger posledního nebo aktuálně probíhajícího výpočtu.

        :return: Instance ActivityLogger nebo None.
        """
        return self._activity_logger

    @property
    def scenario(self):
        """
        Vrátí snímek scénáře nemocnice příslušející k aktuálnímu nebo poslednímu výpočtu.

        :return: Instance HospitalScenario nebo None.
        """
        with self._state_lock:
            return self._scenario

    def configure(
        self,
        scenario: HospitalScenario,
        worker_count: int = 2,
        mode: str = MODE_UNLIMITED,
        limit_count: int = 1,
        timeout_seconds: float = 10.0,
        max_stored_schedules: int = 100,
    ):
        """
        Nastaví scénář a parametry paralelního běhu před zahájením výpočtu.

        :param scenario: Instance HospitalScenario k vyřešení.
        :param worker_count: Počet paralelních výpočetních procesů (alespoň 1).
        :param mode: Režim výpočtu (UNLIMITED, LIMIT nebo TIMEOUT).
        :param limit_count: Maximální počet hledaných rozpisů pro režim LIMIT.
        :param timeout_seconds: Časový limit v sekundách pro režim TIMEOUT.
        :param max_stored_schedules: Maximální počet plných rozpisů uchovávaných v paměti.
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
        if normalized_mode == MODE_TIMEOUT and (
            type(timeout_seconds) not in (int, float) or float(timeout_seconds) <= 0.0
        ):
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
        """
        Zjistí, zda právě probíhá nebo je pozastaven paralelní výpočet.

        :return: True ve stavech RUNNING nebo PAUSED, jinak False.
        """
        with self._state_lock:
            return self._status in (STATUS_RUNNING, STATUS_PAUSED)

    def get_elapsed_seconds(self) -> float:
        """
        Vrátí čistý aktivní čas běhu výpočtu v sekundách (bez doby strávené v pauze).

        :return: Uplynulý aktivní čas v sekundách.
        """
        with self._state_lock:
            return self._compute_elapsed_unlocked()

    def _compute_elapsed_unlocked(self) -> float:
        """
        Interně spočítá aktivní čas běhu při již drženém zámku _state_lock.

        :return: Uplynulý čas v sekundách.
        """
        elapsed = self._accumulated_seconds
        if self._last_resume_timestamp is not None:
            elapsed += time.perf_counter() - self._last_resume_timestamp
        return elapsed

    def get_collected_schedules(self) -> list:
        """
        Vrátí kopii seznamu dosud posbíraných instancí Schedule.

        :return: Seznam nalezených rozpisů uložených v paměti.
        """
        with self._state_lock:
            return list(self._collected_schedules)

    def start(self) -> bool:
        """
        Zahájí fyzicky paralelní vyhledávání rozpisů na pozadí bez blokování volajícího vlákna.

        :return: True, pokud byl výpočet zahájen (nebo ihned vyhodnocen), jinak False.
        """
        with self._state_lock:
            if self._scenario is None:
                raise RuntimeError("Před spuštěním výpočtu musí být nastaven scénář nemocnice.")
            if self._status in (STATUS_RUNNING, STATUS_PAUSED):
                return False

            log_lock = multiprocessing.Lock()
            timestamp_text = time.strftime("%Y%m%d_%H%M%S")
            log_path = os.path.join(self._log_directory, f"activity_{timestamp_text}_{os.getpid()}.log")
            self._activity_logger = ActivityLogger(log_path, log_lock)
            self._activity_logger.log_event(
                "Coordinator",
                "CALCULATION_INIT",
                f"Scénář='{self._scenario.hospital_name}', procesy={self._worker_count}, režim={self._mode}.",
            )

            self._collected_schedules = []
            self._accumulated_seconds = 0.0
            self._last_resume_timestamp = time.perf_counter()

            solver = SequentialSolver(self._scenario)
            is_feasible, message = solver.check_feasibility()
            self._feasibility_message = message
            if not is_feasible:
                self._accumulated_seconds = time.perf_counter() - self._last_resume_timestamp
                self._last_resume_timestamp = None
                self._total_prefix_tasks = 0
                self._prefix_visited_nodes = 0
                self._status = STATUS_INFEASIBLE
                self._finished_event.set()
                self._activity_logger.log_event("Coordinator", "INFEASIBLE", message)
                return True

            total_slots = len(self._scenario.shift_slots)
            max_prefix_depth = max(1, total_slots - 1) if total_slots > 1 else 1
            target_prefixes = max(self._worker_count * 4, 8)
            prefixes, start_slot_index, visited_nodes = solver.generate_prefixes(
                target_prefix_count=target_prefixes,
                max_depth=max_prefix_depth,
            )
            self._prefix_visited_nodes = visited_nodes
            self._total_prefix_tasks = len(prefixes)

            if len(prefixes) == 0:
                self._accumulated_seconds = time.perf_counter() - self._last_resume_timestamp
                self._last_resume_timestamp = None
                self._status = STATUS_COMPLETED
                self._finished_event.set()
                self._activity_logger.log_event(
                    "Coordinator",
                    "NO_PREFIXES",
                    "Žádný platný počáteční prefix neexistuje (0 přípustných rozpisů).",
                )
                return True

            self._initialize_ipc_primitives(prefixes, start_slot_index)
            self._finished_event.clear()
            self._status = STATUS_RUNNING

            for worker in self._workers:
                worker.start()

            self._supervisor_thread = threading.Thread(
                target=self._supervise_execution,
                name="CoordinatorSupervisorThread",
                daemon=True,
            )
            self._supervisor_thread.start()
            return True

    def _initialize_ipc_primitives(self, prefixes: list, start_slot_index: int):
        """
        Vytvoří fronty, události, sdílené hodnoty, pole telemetrie a instance WorkerProcess.

        :param prefixes: Seznam disjunktních prefixů rozpisů.
        :param start_slot_index: Index směny navazující na prefixy.
        """
        self._task_queue = multiprocessing.Queue()
        self._result_queue = multiprocessing.Queue()
        self._run_event = multiprocessing.Event()
        self._run_event.set()
        self._stop_event = multiprocessing.Event()

        self._found_count = multiprocessing.Value("i", 0)
        self._stored_count = multiprocessing.Value("i", 0)
        self._completed_tasks_count = multiprocessing.Value("i", 0)

        self._worker_states = multiprocessing.Array("i", [WORKER_IDLE] * self._worker_count)
        self._worker_current_task = multiprocessing.Array("i", [-1] * self._worker_count)
        self._worker_visited_nodes = multiprocessing.Array("q", [0] * self._worker_count)
        self._worker_found_schedules = multiprocessing.Array("i", [0] * self._worker_count)
        self._worker_pids = multiprocessing.Array("i", [0] * self._worker_count)

        for task_index in range(len(prefixes)):
            self._task_queue.put((task_index + 1, prefixes[task_index]))
        for unused_sentinel_index in range(self._worker_count):
            self._task_queue.put(None)

        effective_storage_cap = self._max_stored_schedules
        if self._mode == MODE_LIMIT:
            effective_storage_cap = min(self._max_stored_schedules, self._limit_count)

        self._workers = []
        for worker_index in range(self._worker_count):
            worker = WorkerProcess(
                worker_index=worker_index,
                scenario=self._scenario,
                start_slot_index=start_slot_index,
                mode=self._mode,
                limit_count=self._limit_count if self._mode == MODE_LIMIT else None,
                max_stored_schedules=effective_storage_cap,
                task_queue=self._task_queue,
                result_queue=self._result_queue,
                run_event=self._run_event,
                stop_event=self._stop_event,
                found_count=self._found_count,
                stored_count=self._stored_count,
                completed_tasks_count=self._completed_tasks_count,
                worker_states=self._worker_states,
                worker_current_task=self._worker_current_task,
                worker_visited_nodes=self._worker_visited_nodes,
                worker_found_schedules=self._worker_found_schedules,
                worker_pids=self._worker_pids,
                activity_logger=self._activity_logger,
            )
            self._workers.append(worker)

        self._activity_logger.log_event(
            "Coordinator",
            "TASKS_ENQUEUED",
            f"Vloženo {len(prefixes)} disjunktních prefixových úloh (hloubka směn: {start_slot_index}).",
        )

    def _supervise_execution(self):
        """Vlákno na pozadí odebírající výsledky z fronty, hlídající TIMEOUT a uklízející procesy."""
        timeout_expired = False
        stopped_by_user = False

        while True:
            self._drain_available_results()

            with self._state_lock:
                current_status = self._status
                elapsed = self._compute_elapsed_unlocked()
                if current_status == STATUS_STOPPED:
                    stopped_by_user = True

            if (
                self._mode == MODE_TIMEOUT
                and not timeout_expired
                and current_status == STATUS_RUNNING
                and elapsed >= self._timeout_seconds
            ):
                timeout_expired = True
                self._activity_logger.log_event(
                    "SupervisorThread",
                    "TIMEOUT_REACHED",
                    f"Vypršel časový limit {self._timeout_seconds:.2f} s, zastavuji pracovníky.",
                )
                self._stop_event.set()
                self._run_event.set()

            any_worker_alive = False
            for worker in self._workers:
                if worker.is_alive():
                    any_worker_alive = True
                    break

            if not any_worker_alive:
                break
            time.sleep(0.02)

        self._drain_available_results()
        self._drain_queue_quietly(self._task_queue)

        for worker in self._workers:
            worker.join(timeout=2.0)

        self._drain_available_results()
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
            final_found = self._found_count.value if self._found_count is not None else 0
            final_elapsed = self._accumulated_seconds

        self._activity_logger.log_event(
            "SupervisorThread",
            "CALCULATION_END",
            f"Stav={final_status}, nalezeno={final_found}, aktivní čas={final_elapsed:.3f} s.",
        )
        self._finished_event.set()

    def _drain_available_results(self):
        """Odebere všechny aktuálně dostupné rozpisy z výstupní procesové fronty do paměti."""
        if self._result_queue is None:
            return
        while True:
            try:
                raw_assignments = self._result_queue.get_nowait()
            except Empty:
                break
            schedule = Schedule(list(raw_assignments))
            with self._state_lock:
                self._collected_schedules.append(schedule)

    @staticmethod
    def _drain_queue_quietly(target_queue):
        """
        Vyprázdní zbývající prvky z procesové fronty, aby neblokovaly ukončení procesů.

        :param target_queue: Instance multiprocessing.Queue k vyprázdnění.
        """
        if target_queue is None:
            return
        while True:
            try:
                target_queue.get_nowait()
            except Empty:
                break
            except OSError:
                break

    def _close_queues(self):
        """Uzavře meziprocesové fronty po ukončení všech výpočetních procesů."""
        for current_queue in (self._task_queue, self._result_queue):
            if current_queue is not None:
                try:
                    current_queue.close()
                    current_queue.join_thread()
                except OSError:
                    pass

    def pause(self) -> bool:
        """
        Pozastaví činnost všech výpočetních procesů pomocí primitiva Event.

        :return: True, pokud byl běžící výpočet pozastaven, jinak False.
        """
        with self._state_lock:
            if self._status != STATUS_RUNNING or self._run_event is None:
                return False
            self._run_event.clear()
            if self._last_resume_timestamp is not None:
                self._accumulated_seconds += time.perf_counter() - self._last_resume_timestamp
                self._last_resume_timestamp = None
            self._status = STATUS_PAUSED
        self._activity_logger.log_event("Coordinator", "PAUSE_COMMAND", "Uživatel pozastavil výpočet.")
        return True

    def resume(self) -> bool:
        """
        Obnoví pozastavený výpočet probuzením všech čekajících výpočetních procesů.

        :return: True, pokud byl pozastavený výpočet obnoven, jinak False.
        """
        with self._state_lock:
            if self._status != STATUS_PAUSED or self._run_event is None:
                return False
            self._last_resume_timestamp = time.perf_counter()
            self._status = STATUS_RUNNING
            self._run_event.set()
        self._activity_logger.log_event("Coordinator", "RESUME_COMMAND", "Uživatel obnovil výpočet.")
        return True

    def stop(self) -> bool:
        """
        Bezodkladně a čistě ukončí probíhající nebo pozastavený výpočet i všechny jeho procesy.

        :return: True, pokud byl aktivní výpočet zastaven, jinak False.
        """
        with self._state_lock:
            if self._status not in (STATUS_RUNNING, STATUS_PAUSED):
                return False
            if self._last_resume_timestamp is not None:
                self._accumulated_seconds += time.perf_counter() - self._last_resume_timestamp
                self._last_resume_timestamp = None
            self._status = STATUS_STOPPED
            if self._stop_event is not None:
                self._stop_event.set()
            if self._run_event is not None:
                self._run_event.set()

        if self._activity_logger is not None:
            self._activity_logger.log_event("Coordinator", "STOP_COMMAND", "Vyžádáno okamžité zastavení výpočtu.")

        self._finished_event.wait(timeout=5.0)
        for worker in self._workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=1.0)
        return True

    def restart(self) -> bool:
        """
        Ukončí aktuální výpočet, vynuluje stav a zahájí vyhledávání znovu od začátku.

        :return: True po úspěšném novém spuštění výpočtu.
        """
        if self.is_active():
            self.stop()
        if self._activity_logger is not None:
            self._activity_logger.log_event("Coordinator", "RESTART_COMMAND", "Provádím restart výpočtu.")
        return self.start()

    def wait_until_finished(self, timeout=None) -> bool:
        """
        Počká na dokončení běžícího výpočtu (využitelné v testech nebo na přání uživatele).

        :param timeout: Maximální doba čekání v sekundách nebo None pro neomezené čekání.
        :return: True, pokud výpočet skončil před uplynutím timeoutu, jinak False.
        """
        return self._finished_event.wait(timeout=timeout)

    def get_status(self) -> dict:
        """
        Sestaví okamžitý přehled o celkovém stavu výpočtu i činnosti každého jednotlivého procesu.

        :return: Slovník s kompletní diagnostikou výpočtu a seznamem pracovníků.
        """
        with self._state_lock:
            status_code = self._status
            elapsed = self._compute_elapsed_unlocked()
            stored_schedules_count = len(self._collected_schedules)
            hospital_name = self._scenario.hospital_name if self._scenario is not None else "(nenastaveno)"
            mode = self._mode
            limit_count = self._limit_count
            timeout_seconds = self._timeout_seconds
            total_tasks = self._total_prefix_tasks
            prefix_nodes = self._prefix_visited_nodes
            feasibility_message = self._feasibility_message

        found_total = self._found_count.value if self._found_count is not None else 0
        completed_tasks = self._completed_tasks_count.value if self._completed_tasks_count is not None else 0

        workers_report = []
        workers_nodes_sum = 0
        if self._worker_states is not None:
            for index in range(self._worker_count):
                state_number = self._worker_states[index]
                visited_nodes = self._worker_visited_nodes[index]
                workers_nodes_sum += visited_nodes
                workers_report.append({
                    "worker_name": f"Worker-{index + 1}",
                    "pid": self._worker_pids[index],
                    "state": WORKER_STATE_LABELS.get(state_number, "NEZNÁMÝ"),
                    "current_task": self._worker_current_task[index],
                    "visited_nodes": visited_nodes,
                    "found_schedules": self._worker_found_schedules[index],
                })

        return {
            "status": status_code,
            "hospital_name": hospital_name,
            "mode": mode,
            "limit_count": limit_count,
            "timeout_seconds": timeout_seconds,
            "worker_count": self._worker_count,
            "elapsed_seconds": elapsed,
            "found_count": found_total,
            "stored_schedules_count": stored_schedules_count,
            "completed_tasks": completed_tasks,
            "total_tasks": total_tasks,
            "total_visited_nodes": prefix_nodes + workers_nodes_sum,
            "feasibility_message": feasibility_message,
            "log_file_path": self._activity_logger.log_file_path if self._activity_logger is not None else None,
            "workers": workers_report,
        }

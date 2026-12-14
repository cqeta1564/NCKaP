"""Unit testy fyzicky paralelního výpočetního enginu, synchronizace, limitů, pauzy a logování."""

import os
import shutil
import time
import unittest

from src.engine.parallel_coordinator import (
    ParallelCoordinator,
    STATUS_COMPLETED,
    STATUS_INFEASIBLE,
    STATUS_PAUSED,
    STATUS_STOPPED,
    STATUS_TIMEOUT,
)
from src.engine.sequential_solver import SequentialSolver
from src.engine.worker_process import MODE_LIMIT, MODE_TIMEOUT, MODE_UNLIMITED
from src.model.doctor import Doctor, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.rules.rules import (
    DoctorAvailabilityRule,
    MaxOneShiftPerDayRule,
    RestAfterNightShiftRule,
)


class TestParallelEngine(unittest.TestCase):
    """Ověřuje paralelní prohledávání bez duplicit, LIMIT, TIMEOUT, PAUSE/RESUME, STOP a logy."""

    def setUp(self):
        """Vytvoří dočasnou testovací složku pro logy jednotlivých paralelních běhů."""
        self.test_log_dir = os.path.join("logs", "test_parallel_runs")
        if os.path.isdir(self.test_log_dir):
            shutil.rmtree(self.test_log_dir)
        if not os.path.isdir("logs"):
            os.mkdir("logs")
        os.mkdir(self.test_log_dir)

    def tearDown(self):
        """Odstraní dočasnou testovací složku logů po doběhnutí testu."""
        if os.path.isdir(self.test_log_dir):
            shutil.rmtree(self.test_log_dir)

    @staticmethod
    def _build_medium_scenario(total_days: int = 4) -> HospitalScenario:
        """
        Vytvoří testovací scénář se známým konečným počtem řešení pro porovnání se sekvenčním během.

        :param total_days: Počet plánovaných dnů.
        :return: Instance HospitalScenario.
        """
        doctors = [
            Doctor("Adam"),
            Doctor("Barbora"),
            Doctor("Cyril"),
            Doctor("David"),
        ]
        rules = [
            MaxOneShiftPerDayRule(),
            RestAfterNightShiftRule(),
            DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_NIGHT),
        ]
        return HospitalScenario(
            hospital_name="Paralelní test",
            total_days=total_days,
            doctors=doctors,
            start_weekday=0,
            rules=rules,
        )

    def test_parallel_unlimited_matches_sequential_without_duplicates(self):
        """Ověří, že paralelní běh na více procesech najde přesně stejná řešení bez jediné duplicity."""
        scenario = self._build_medium_scenario(total_days=3)
        sequential_schedules, sequential_count, unused_nodes = SequentialSolver(scenario).solve(
            max_stored_schedules=5000
        )

        coordinator = ParallelCoordinator(log_directory=self.test_log_dir)
        coordinator.configure(
            scenario=scenario,
            worker_count=3,
            mode=MODE_UNLIMITED,
            max_stored_schedules=5000,
        )
        self.assertTrue(coordinator.start())
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))

        status = coordinator.get_status()
        parallel_schedules = coordinator.get_collected_schedules()

        self.assertEqual(status["status"], STATUS_COMPLETED)
        self.assertEqual(status["found_count"], sequential_count)
        self.assertEqual(len(parallel_schedules), sequential_count)
        self.assertEqual(set(parallel_schedules), set(sequential_schedules))

        recent_logs = coordinator.activity_logger.read_recent_lines(100)
        self.assertTrue(len(recent_logs) >= 4)

    def test_parallel_limit_mode_stops_at_exact_count(self):
        """Ověří, že v režimu LIMIT N více procesů atomicky nepřekročí požadovaný počet N."""
        scenario = self._build_medium_scenario(total_days=4)
        coordinator = ParallelCoordinator(log_directory=self.test_log_dir)
        coordinator.configure(
            scenario=scenario,
            worker_count=3,
            mode=MODE_LIMIT,
            limit_count=7,
        )
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))

        status = coordinator.get_status()
        collected = coordinator.get_collected_schedules()
        self.assertEqual(status["status"], STATUS_COMPLETED)
        self.assertEqual(status["found_count"], 7)
        self.assertEqual(len(collected), 7)
        self.assertEqual(len(set(collected)), 7)

    def test_parallel_timeout_pause_resume_and_stop(self):
        """Ověří interaktivní PAUSE, RESUME a čisté zastavení velkého výpočtu příkazem STOP."""
        large_scenario = HospitalScenario(
            hospital_name="Velký stavový prostor",
            total_days=7,
            doctors=[
                Doctor("Adam"),
                Doctor("Barbora"),
                Doctor("Cyril"),
                Doctor("David"),
                Doctor("Eva"),
                Doctor("Filip"),
            ],
            weekday_day_doctors=2,
            weekend_day_doctors=2,
            weekday_night_doctors=2,
            weekend_night_doctors=2,
            rules=[MaxOneShiftPerDayRule()],
        )
        coordinator = ParallelCoordinator(log_directory=self.test_log_dir)
        coordinator.configure(
            scenario=large_scenario,
            worker_count=2,
            mode=MODE_UNLIMITED,
            max_stored_schedules=20,
        )
        coordinator.start()
        time.sleep(0.25)

        self.assertTrue(coordinator.pause())
        time.sleep(0.15)
        paused_status = coordinator.get_status()
        self.assertEqual(paused_status["status"], STATUS_PAUSED)
        count_at_pause = paused_status["found_count"]
        time.sleep(0.15)
        self.assertEqual(coordinator.get_status()["found_count"], count_at_pause)

        self.assertTrue(coordinator.resume())
        time.sleep(0.15)
        self.assertTrue(coordinator.stop())
        stopped_status = coordinator.get_status()
        self.assertEqual(stopped_status["status"], STATUS_STOPPED)
        self.assertFalse(coordinator.is_active())

    def test_parallel_timeout_mode_terminates_automatically(self):
        """Ověří automatické ukončení velkého prohledávání po vypršení časového limitu TIMEOUT X."""
        large_scenario = HospitalScenario(
            hospital_name="Timeout test",
            total_days=7,
            doctors=[
                Doctor("Adam"),
                Doctor("Barbora"),
                Doctor("Cyril"),
                Doctor("David"),
                Doctor("Eva"),
                Doctor("Filip"),
            ],
            weekday_day_doctors=2,
            weekend_day_doctors=2,
            weekday_night_doctors=2,
            weekend_night_doctors=2,
            rules=[MaxOneShiftPerDayRule()],
        )
        coordinator = ParallelCoordinator(log_directory=self.test_log_dir)
        coordinator.configure(
            scenario=large_scenario,
            worker_count=2,
            mode=MODE_TIMEOUT,
            timeout_seconds=0.35,
            max_stored_schedules=15,
        )
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=10.0))
        final_status = coordinator.get_status()
        self.assertEqual(final_status["status"], STATUS_TIMEOUT)
        self.assertGreater(final_status["found_count"], 0)

    def test_parallel_infeasible_scenario_handled_immediately(self):
        """Ověří okamžité označení neřešitelného scénáře stavem INFEASIBLE bez spouštění procesů."""
        infeasible = HospitalScenario(
            hospital_name="Nedostatek lékařů",
            total_days=2,
            doctors=[Doctor("Adam")],
            weekday_day_doctors=1,
            weekday_night_doctors=1,
            rules=[MaxOneShiftPerDayRule()],
        )
        coordinator = ParallelCoordinator(log_directory=self.test_log_dir)
        coordinator.configure(scenario=infeasible, worker_count=2, mode=MODE_UNLIMITED)
        coordinator.start()
        self.assertEqual(coordinator.get_status()["status"], STATUS_INFEASIBLE)


if __name__ == "__main__":
    unittest.main()

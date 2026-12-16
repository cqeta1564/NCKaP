"""Unit testy doménového modelu nemocnice, lékařů, směn a rozpisů."""

import unittest

from src.model.doctor import Doctor, SHIFT_ANY, SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.model.schedule import Schedule
from src.model.shift_slot import ShiftSlot


class TestModel(unittest.TestCase):
    """Ověřuje funkčnost, zapouzdření a chybové stavy doménových tříd."""

    def test_doctor_creation_validation_and_hashing(self):
        """Ověří vytvoření lékaře, normalizaci atestací, validace a fungování v množině."""
        doctor = Doctor("  Gabriela ", ["Chirurgie", " Intenzivni_Medicina "], "night")
        self.assertEqual(doctor.name, "Gabriela")
        self.assertTrue(doctor.has_qualification("chirurgie"))
        self.assertTrue(doctor.prefers_shift(SHIFT_NIGHT))
        self.assertFalse(doctor.prefers_shift(SHIFT_DAY))

        reconstructed = Doctor.from_dictionary(doctor.to_dictionary())
        self.assertEqual(len({doctor, reconstructed, Doctor("Adam")}), 2)

        for invalid_call in (
            lambda: Doctor(""),
            lambda: Doctor(123),
            lambda: Doctor("Adam", [""]),
            lambda: Doctor("Adam", [], "MORNING"),
            lambda: Doctor.from_dictionary({"qualifications": []}),
        ):
            with self.assertRaises(ValueError):
                invalid_call()

    def test_shift_slot_qualifications_and_validation(self):
        """Ověří detekci víkendu, týdne, kontrolu atestací a vyhození chyb na neplatné vstupy."""
        saturday = ShiftSlot(10, 5, 5, SHIFT_DAY, 2, {"chirurgie": 1})
        self.assertTrue(saturday.is_weekend())
        self.assertEqual(saturday.week_index(), 0)
        self.assertEqual(saturday.weekday_name(), "Sobota")
        self.assertTrue(saturday.are_qualifications_satisfied([Doctor("Adam", ["chirurgie"]), Doctor("David")]))
        self.assertFalse(saturday.are_qualifications_satisfied([Doctor("David"), Doctor("Hana", ["anesteziologie"])]))

        for invalid_call in (
            lambda: ShiftSlot(0, 0, 7, SHIFT_DAY, 1),
            lambda: ShiftSlot(0, 0, 0, "EVENING", 1),
            lambda: ShiftSlot(0, 0, 0, SHIFT_DAY, -1),
            lambda: ShiftSlot(0, 0, 0, SHIFT_DAY, True),
            lambda: ShiftSlot(0, 0, 0, SHIFT_DAY, 1, {"chirurgie": 2}),
        ):
            with self.assertRaises(ValueError):
                invalid_call()

    def test_hospital_scenario_and_schedule_formatting(self):
        """Ověří generování směn scénáře, detekci duplicit lékařů a formátování rozpisu."""
        doctors = [Doctor("Adam", ["chirurgie"]), Doctor("Barbora"), Doctor("Cyril")]
        scenario = HospitalScenario("Chirurgie", 7, doctors, 0, 3, 2, 2, 2)
        self.assertEqual(len(scenario.shift_slots), 14)
        self.assertEqual(scenario.get_slot(0).required_doctors_count, 3)
        self.assertEqual(scenario.get_slot(10).required_doctors_count, 2)
        self.assertEqual(scenario.get_doctor_index("Barbora"), 1)

        with self.assertRaises(KeyError):
            scenario.get_doctor_index("Neexistujici")
        with self.assertRaises(ValueError):
            HospitalScenario("Chirurgie", 2, [Doctor("Adam"), Doctor("Adam")])

        short_scenario = HospitalScenario("Interna", 1, doctors[:2], weekday_day_doctors=2, weekday_night_doctors=1)
        first_schedule = Schedule([(0, 1), (1,)])
        reordered = Schedule([(1, 0), (1,)])
        self.assertEqual(first_schedule, reordered)
        self.assertEqual(len({first_schedule, reordered}), 1)
        formatted = first_schedule.format_for_doctors(short_scenario)
        self.assertIn("Interna", formatted)
        self.assertIn("Adam [chirurgie]", formatted)
        self.assertIn("Barbora", formatted)


if __name__ == "__main__":
    unittest.main()

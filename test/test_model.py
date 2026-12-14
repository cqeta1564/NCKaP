"""Unit testy doménového modelu nemocnice, lékařů, směn a rozpisů."""

import unittest

from src.model.doctor import Doctor, SHIFT_ANY, SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.model.schedule import Schedule
from src.model.shift_slot import ShiftSlot


class TestModel(unittest.TestCase):
    """Ověřuje funkčnost, zapouzdření a chybové stavy doménových tříd."""

    def test_doctor_creation_and_qualifications(self):
        """Ověří vytvoření lékaře, normalizaci atestací a kontrolu preference."""
        doctor = Doctor("  Gabriela ", ["Chirurgie", " Intenzivni_Medicina "], "night")
        self.assertEqual(doctor.name, "Gabriela")
        self.assertTrue(doctor.has_qualification("chirurgie"))
        self.assertTrue(doctor.has_qualification("INTENZIVNI_MEDICINA"))
        self.assertFalse(doctor.has_qualification("anesteziologie"))
        self.assertEqual(doctor.preferred_shift_type, SHIFT_NIGHT)
        self.assertTrue(doctor.prefers_shift(SHIFT_NIGHT))
        self.assertFalse(doctor.prefers_shift(SHIFT_DAY))

    def test_doctor_invalid_inputs_raise_value_error(self):
        """Ověří, že neplatné vstupy při tvorbě lékaře vyhodí ValueError."""
        with self.assertRaises(ValueError):
            Doctor("")
        with self.assertRaises(ValueError):
            Doctor("   ")
        with self.assertRaises(ValueError):
            Doctor(123)
        with self.assertRaises(ValueError):
            Doctor("Adam", [""])
        with self.assertRaises(ValueError):
            Doctor("Adam", [], "MORNING")
        with self.assertRaises(ValueError):
            Doctor.from_dictionary({"qualifications": []})

    def test_doctor_dictionary_roundtrip_and_set_hashing(self):
        """Ověří serializaci lékaře do slovníku a fungování __eq__ a __hash__ v množině."""
        original = Doctor("Adam", ["chirurgie"], SHIFT_ANY)
        reconstructed = Doctor.from_dictionary(original.to_dictionary())
        different = Doctor("Barbora")
        unique_doctors = set()
        unique_doctors.add(original)
        unique_doctors.add(reconstructed)
        unique_doctors.add(different)
        self.assertEqual(len(unique_doctors), 2)

    def test_shift_slot_qualifications_and_weekend_detection(self):
        """Ověří detekci víkendu, výpočet týdne a kontrolu požadovaných atestací."""
        surgeon = Doctor("Adam", ["chirurgie"])
        junior = Doctor("David")
        anesthetist = Doctor("Hana", ["anesteziologie"])

        saturday_slot = ShiftSlot(
            slot_index=10,
            day_index=5,
            weekday=5,
            shift_type=SHIFT_DAY,
            required_doctors_count=2,
            required_qualifications={"chirurgie": 1},
        )
        self.assertTrue(saturday_slot.is_weekend())
        self.assertEqual(saturday_slot.week_index(), 0)
        self.assertEqual(saturday_slot.weekday_name(), "Sobota")
        self.assertTrue(saturday_slot.are_qualifications_satisfied([surgeon, junior]))
        self.assertFalse(saturday_slot.are_qualifications_satisfied([junior, anesthetist]))

    def test_shift_slot_invalid_parameters(self):
        """Ověří vyhození výjimek při neplatných parametrech směny."""
        with self.assertRaises(ValueError):
            ShiftSlot(0, 0, 7, SHIFT_DAY, 1)
        with self.assertRaises(ValueError):
            ShiftSlot(0, 0, 0, "EVENING", 1)
        with self.assertRaises(ValueError):
            ShiftSlot(0, 0, 0, SHIFT_DAY, -1)
        with self.assertRaises(ValueError):
            ShiftSlot(0, 0, 0, SHIFT_DAY, True)
        with self.assertRaises(ValueError):
            ShiftSlot(0, 0, 0, SHIFT_DAY, 1, {"chirurgie": 2})

    def test_hospital_scenario_generates_slots_and_detects_duplicates(self):
        """Ověří generování směn scénáře pro všední dny i víkendy a zákaz duplicit lékařů."""
        doctors = [Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril")]
        scenario = HospitalScenario(
            hospital_name="Chirurgie",
            total_days=7,
            doctors=doctors,
            start_weekday=0,
            weekday_day_doctors=3,
            weekend_day_doctors=2,
            weekday_night_doctors=2,
            weekend_night_doctors=2,
        )
        self.assertEqual(len(scenario.shift_slots), 14)
        self.assertEqual(scenario.get_slot(0).required_doctors_count, 3)
        self.assertEqual(scenario.get_slot(10).required_doctors_count, 2)
        self.assertEqual(scenario.get_doctor_index("Barbora"), 1)

        with self.assertRaises(KeyError):
            scenario.get_doctor_index("Neexistujici")

        with self.assertRaises(ValueError):
            HospitalScenario("Chirurgie", 2, [Doctor("Adam"), Doctor("Adam")])

    def test_schedule_deduplication_and_formatting(self):
        """Ověří, že pořadí lékařů v rámci jedné směny nevytváří duplicitní rozpis."""
        doctors = [Doctor("Adam", ["chirurgie"]), Doctor("Barbora")]
        scenario = HospitalScenario(
            hospital_name="Interna",
            total_days=1,
            doctors=doctors,
            weekday_day_doctors=2,
            weekday_night_doctors=1,
        )
        schedule_first = Schedule([(0, 1), (1,)])
        schedule_reordered = Schedule([(1, 0), (1,)])

        self.assertEqual(schedule_first, schedule_reordered)
        schedule_set = {schedule_first, schedule_reordered}
        self.assertEqual(len(schedule_set), 1)

        formatted_text = schedule_first.format_for_doctors(scenario)
        self.assertIn("Interna", formatted_text)
        self.assertIn("Adam [chirurgie]", formatted_text)
        self.assertIn("Barbora", formatted_text)


if __name__ == "__main__":
    unittest.main()

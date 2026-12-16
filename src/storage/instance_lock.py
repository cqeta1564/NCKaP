"""Modul implementující binární souborový zámek proti souběžnému spuštění dvou instancí aplikace."""

import os

UNLOCKED_BYTE = b"\x00"
LOCKED_BYTE = b"\xFF"


class InstanceLock:
    """Zabraňuje dvojímu spuštění programu pomocí prvního bajtu binárního souboru lock.dat."""

    def __init__(self, lock_file_path: str = "lock.dat"):
        """Inicializuje správce binárního souborového zámku pro zadanou cestu."""
        if type(lock_file_path) is not str or len(lock_file_path.strip()) == 0:
            raise ValueError("Cesta k souboru zámku musí být neprázdný řetězec.")
        self._lock_file_path = lock_file_path
        self._is_acquired = False

    @property
    def lock_file_path(self) -> str:
        """Vrátí cestu k binárnímu souboru zámku."""
        return self._lock_file_path

    @property
    def is_acquired(self) -> bool:
        """Zjistí, zda tato instance aktuálně drží zámek."""
        return self._is_acquired

    def acquire(self, force_unlock: bool = False) -> bool:
        """Pokusí se zamknout soubor zápisem bajtu 0xFF, pokud je v něm uložen bajt 0x00.

        :param force_unlock: True pro vynucené uvolnění zámku po pádu OS.
        :return: True při úspěšném získání zámku, jinak False.
        """
        if not os.path.isfile(self._lock_file_path) or force_unlock:
            self._write_single_byte(UNLOCKED_BYTE)
        with open(self._lock_file_path, "rb") as lock_file:
            current_byte = lock_file.read(1)
        if len(current_byte) > 0 and current_byte != UNLOCKED_BYTE:
            return False
        self._write_single_byte(LOCKED_BYTE)
        self._is_acquired = True
        return True

    def release(self):
        """Uvolní souborový zámek přepsáním prvního bajtu zpět na 0x00."""
        if self._is_acquired:
            self._write_single_byte(UNLOCKED_BYTE)
            self._is_acquired = False

    def _write_single_byte(self, byte_value: bytes):
        """Zapíše jeden bajt do souboru zámku a okamžitě vyprázdní buffer na disk."""
        with open(self._lock_file_path, "wb") as lock_file:
            lock_file.write(byte_value)
            lock_file.flush()

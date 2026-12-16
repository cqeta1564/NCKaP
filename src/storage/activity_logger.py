"""Modul zajišťující crash-safe záznam činnosti procesů a vláken na disk s okamžitým flush()."""

import datetime
import os


def ensure_directory(directory_path: str):
    """Postupně vytvoří chybějící nadřazené složky pomocí os.mkdir."""
    if len(directory_path) == 0 or os.path.isdir(directory_path):
        return
    parent_path = os.path.dirname(directory_path)
    if len(parent_path) > 0 and parent_path != directory_path and not os.path.isdir(parent_path):
        ensure_directory(parent_path)
    if not os.path.isdir(directory_path):
        os.mkdir(directory_path)


class ActivityLogger:
    """Zapisuje události procesů a vláken do souboru pod zámkem s okamžitým vyprázdněním bufferu."""

    def __init__(self, log_file_path: str, write_lock=None):
        """Inicializuje logger pro zápis do zadaného souboru a vytvoří jeho složku.

        :param log_file_path: Cesta k cílovému logovacímu souboru.
        :param write_lock: Synchronizační zámek (např. multiprocessing.Lock) nebo None.
        """
        if type(log_file_path) is not str or len(log_file_path.strip()) == 0:
            raise ValueError("Cesta k logovacímu souboru musí být neprázdný řetězec.")
        self._log_file_path = log_file_path
        self._write_lock = write_lock
        ensure_directory(os.path.dirname(os.path.abspath(log_file_path)))

    @property
    def log_file_path(self) -> str:
        """Vrátí cestu k aktivnímu logovacímu souboru."""
        return self._log_file_path

    def log_event(self, actor_name: str, event_type: str, detail: str):
        """Zapíše jeden časově označený záznam na disk a vynutí jeho uložení voláním flush()."""
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        formatted_line = f"{timestamp} | PID={os.getpid()} | {actor_name} | {event_type} | {detail}\n"
        if self._write_lock is not None:
            with self._write_lock:
                self._append_and_flush(formatted_line)
        else:
            self._append_and_flush(formatted_line)

    def _append_and_flush(self, line: str):
        """Připojí řádek do logu a okamžitě jej zapíše z RAM bufferu na disk."""
        with open(self._log_file_path, "a", encoding="utf-8") as log_file:
            log_file.write(line)
            log_file.flush()

    def read_recent_lines(self, max_lines: int = 30) -> list:
        """Načte posledních max_lines řádků z logovacího souboru."""
        if not os.path.isfile(self._log_file_path):
            return []
        with open(self._log_file_path, "r", encoding="utf-8") as log_file:
            lines = [line.rstrip("\r\n") for line in log_file]
        return lines[-max_lines:] if max_lines > 0 and len(lines) > max_lines else lines

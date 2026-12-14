"""Modul zajišťující crash-safe záznam činnosti procesů a vláken na disk s okamžitým flush()."""

import datetime
import os


class ActivityLogger:
    """Zapisuje události procesů a vláken do souboru s meziprocesovým zámkem a okamžitým flush()."""

    def __init__(self, log_file_path: str, write_lock=None):
        """
        Inicializuje logger pro zápis do zadaného souboru a zajistí existenci cílové složky.

        :param log_file_path: Cesta k cílovému logovacímu souboru.
        :param write_lock: Synchronizační zámek (např. multiprocessing.Lock) nebo None.
        """
        if type(log_file_path) is not str or len(log_file_path.strip()) == 0:
            raise ValueError("Cesta k logovacímu souboru musí být neprázdný řetězec.")
        self._log_file_path = log_file_path
        self._write_lock = write_lock

        parent_directory = os.path.dirname(os.path.abspath(log_file_path))
        self._ensure_directory_exists(parent_directory)

    @staticmethod
    def _ensure_directory_exists(directory_path: str):
        """
        Postupně vytvoří chybějící nadřazené složky pomocí os.mkdir.

        :param directory_path: Cílová cesta ke složce.
        """
        if len(directory_path) == 0 or os.path.isdir(directory_path):
            return
        parent_path = os.path.dirname(directory_path)
        if len(parent_path) > 0 and parent_path != directory_path and not os.path.isdir(parent_path):
            ActivityLogger._ensure_directory_exists(parent_path)
        if not os.path.isdir(directory_path):
            os.mkdir(directory_path)

    @property
    def log_file_path(self) -> str:
        """
        Vrátí cestu k aktivnímu logovacímu souboru.

        :return: Cesta k souboru logu.
        """
        return self._log_file_path

    def log_event(self, actor_name: str, event_type: str, detail: str):
        """
        Zapíše jeden časově označený záznam na disk a vynutí vyprázdnění bufferu voláním flush().

        :param actor_name: Označení vlákna nebo procesu (např. Coordinator, Worker-1).
        :param event_type: Stručný kód události (např. START, TASK_BEGIN, PAUSED, STOPPED).
        :param detail: Podrobná popisná zpráva o činnosti.
        """
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        process_identifier = os.getpid()
        formatted_line = (
            f"{timestamp} | PID={process_identifier} | {actor_name} | {event_type} | {detail}\n"
        )
        if self._write_lock is not None:
            with self._write_lock:
                self._append_and_flush(formatted_line)
        else:
            self._append_and_flush(formatted_line)

    def _append_and_flush(self, line: str):
        """
        Připojí řádek na konec souboru a okamžitě jej zapíše z RAM bufferu na disk.

        :param line: Zformátovaný řádek logu končící odřádkováním.
        """
        with open(self._log_file_path, "a", encoding="utf-8") as log_file:
            log_file.write(line)
            log_file.flush()

    def read_recent_lines(self, max_lines: int = 30) -> list:
        """
        Načte posledních max_lines záznamů z logovacího souboru pro zpětnou analýzu.

        :param max_lines: Maximální počet vrácených koncových řádků.
        :return: Seznam řádků logu bez koncových znaků nového řádku.
        """
        if not os.path.isfile(self._log_file_path):
            return []
        lines = []
        with open(self._log_file_path, "r", encoding="utf-8") as log_file:
            for line in log_file:
                lines.append(line.rstrip("\r\n"))
        if max_lines <= 0 or len(lines) <= max_lines:
            return lines
        return lines[len(lines) - max_lines:]

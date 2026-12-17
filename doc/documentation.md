# Projektová dokumentace: Plánování směn v malé nemocnici (NCKaP)

---

## 1. Identifikace projektu

- **Název projektu:** Plánování směn v malé nemocnici (NCKaP)
- **Autor:** Matyáš Potocký
- **Kontaktní údaje:** `cqeta1564@gmail.com` (GitHub: `https://github.com/cqeta1564/NCKaP`)
- **Název školy:** Střední průmyslová škola elektrotechnická, Praha 2, Ječná 30
- **Předmět a charakter díla:** Školní projekt vypracovaný v rámci předmětu **Programové vybavení (PV)** ve 4. ročníku (školní rok 2026/2027)
- **Datum vypracování:** 15. prosince 2026
- **Verze dokumentace a aplikace:** `1.8.0`

---

## 2. Specifikace požadavků

### 2.1 Cíl a účel aplikace (Business Requirements)
Cílem aplikace je poskytnout univerzální, konfigurovatelný nástroj pro generování a vyhledávání přípustných rozpisů 12hodinových lékařských služeb (denní směna `07:00–19:00` a noční směna `19:00–07:00`) pro libovolné nemocniční oddělení. Protože počet kombinací u vícedenních rozpisů a většího počtu lékařů roste exponenciálně (až do miliard stavů), aplikace musí využívat **skutečný fyzický paralelismus** na více jádrech procesoru a zároveň zůstat po celou dobu běhu interaktivně ovladatelná.

### 2.2 Funkční požadavky (Functional Requirements)
1. **Univerzální model nemocnice:** Podpora libovolného počtu lékařů, odborných atestací (kvalifikací), nezávazných preferencí typu směny, libovolné délky plánovaného období a odlišných personálních i kvalifikačních požadavků pro všední dny a víkendy.
2. **Skládatelný systém pravidel:** Možnost libovolně kombinovat pravidla bez zásahu do zdrojového kódu:
   - maximálně jedna směna denně,
   - povinný odpočinek po noční směně (zákaz nástupu na denní směnu následující den),
   - omezení maximálního počtu po sobě jdoucích nočních směn, denních směn nebo pracovních dnů,
   - individuální dostupnost (dovolené, konference, zakázané dny v týdnu včetně výjimek, omezení na denní/noční směny ve vybraném časovém okně),
   - minimální a maximální počet směn za týden nebo za celé období,
   - vzájemné vztahy lékařů na směně (zákaz společné služby, podmíněná služba jen o víkendu, povinný dohled atestovaného školitele).
3. **Předběžná kontrola proveditelnosti a konfliktů:** Okamžité odhalení neřešitelných situací (nedostatek lékařů, chybějící atestace, spor mezi dovolenou a přikázaným minimem směn) ještě před spuštěním výpočetních procesů.
4. **Tři režimy vyhledávání:**
   - `UNLIMITED` (**BEZ OMEZENÍ**) – vyhledání a přesné spočítání všech přípustných rozpisů (64bitové počítadlo pro miliardy stavů),
   - `LIMIT` (**LIMIT N**) – vyhledání nejvýše `N` různých přípustných rozpisů a okamžité zastavení,
   - `TIMEOUT` (**TIMEOUT X**) – vyhledávání po dobu maximálně `X` aktivních sekund.
5. **Interaktivní řízení i změna konfigurace za běhu:** Po startu aplikace sama nespouští žádný výpočet. Během výpočtu umožňuje operace `START`, `STATUS` (včetně detailu každého pracovního procesu), `PAUSE` (0 % CPU), `RESUME`, `RESTART`, `STOP`, bezodkladné ukončení `EXIT` i živé znovunačtení upraveného JSON scénáře nebo změnu režimu za běhu.
6. **Prezentace a export výsledků:** Srozumitelný kalendářní výpis pro lékaře včetně souhrnné statistiky odsloužených směn a export do souboru `TXT`.
7. **Diagnostika a ochrana běhu:** Průběžné crash-safe logování činnosti všech vláken a procesů na disk s vynuceným zápisem `flush()` a binární souborový zámek `lock.dat` proti dvojímu spuštění aplikace.

### 2.3 Přehled případů užití (UML Use Case Diagram)

```mermaid
flowchart LR
    USER["Uživatel (Plánovač / Vyučující)"]
    UC1["Načíst, upravit a živě znovu načíst scénář a pravidla (JSON i za běhu)"]
    UC2["Nastavit počet procesů a režim (UNLIMITED / LIMIT / TIMEOUT)"]
    UC3["Spustit paralelní generování rozpisů (START)"]
    UC4["Zobrazit živý stav výpočtu a jednotlivých procesů (STATUS / Sledování)"]
    UC5["Pozastavit a obnovit výpočet (PAUSE / RESUME)"]
    UC6["Restartovat nebo zastavit výpočet (RESTART / STOP / EXIT)"]
    UC7["Prohlédnout rozpisy a exportovat je (TXT / CSV / JSON)"]
    UC8["Analyzovat crash-safe log procesů a vláken"]

    USER --> UC1
    USER --> UC2
    USER --> UC3
    USER --> UC4
    USER --> UC5
    USER --> UC6
    USER --> UC7
    USER --> UC8
```

---

## 3. Architektura aplikace a návrhové vzory (Strukturální UML diagramy)

Aplikace je záměrně navržena co nejjednodušeji ve **4 logických modulech** přímo ve složce `src/` podle principu jediné odpovědnosti (**SRP**):
- `src/model.py` – třída `Doctor`, rozhraní `SchedulingRuleInterface`, univerzální třída `HospitalRule` (všech 6 typů pravidel), `HospitalScenario` a funkce `load_scenario`,
- `src/solver.py` – generátor kombinací `generate_combinations` (`yield`), předběžná kontrola proveditelnosti, generátor prefixů a rekurzivní funkce `backtrack`,
- `src/engine.py` – crash-safe `ActivityLogger` (`flush()` + `Lock`), binární zámek `InstanceLock` (`lock.dat`), paralelní proces `Worker` a koordinátor `ParallelEngine`,
- `src/main.py` – validované načítání čísel `read_number`, interaktivní konzolová smyčka `run_menu` a vstupní bod `run_application`.

### 3.1 Použité návrhové vzory
1. **Polymorfní rozhraní / Strategy (`SchedulingRuleInterface`):** Každé pravidlo zapouzdřuje vlastní validační a ořezávací algoritmus za jednotným rozhraním (implementovaným v Pythonu přes `NotImplementedError`).
2. **Factory Method (`RuleFactory.create_rule`, `Doctor.from_dictionary`):** Statické tovární metody vytvářejí instance doménových objektů a pravidel z deklarativních JSON slovníků.
3. **Producer–Consumer se Sentinelem (`None`):** Koordinátor naplní `multiprocessing.Queue` disjunktními prefixovými úlohami a na konec vloží ukončovací tokeny `None` (jeden pro každý proces). Výpočetní procesy úlohy odebírají a výsledky posílají do `result_queue`, kterou průběžně vyprazdňuje dohledové vlákno.
4. **Worker Pool (`ParallelCoordinator` + `WorkerProcess`):** Spravuje konfigurovatelnou skupinu OS procesů dědících z `multiprocessing.Process`.
5. **Dependency Injection:** Závislosti (koordinátor, scénář, logger, čtečka vstupů) jsou injektovány konstruktorem bez globálních proměnných.

### 3.2 UML diagram tříd (Class Diagram)

```mermaid
classDiagram
    class Doctor {
        -_name: str
        -_qualifications: set
        -_preferred_shift_type: str
        +has_qualification(qualification: str) bool
        +prefers_shift(shift_type: str) bool
        +to_dictionary() dict
        +from_dictionary(data: dict)$ Doctor
    }

    class ShiftSlot {
        -_slot_index: int
        -_day_index: int
        -_weekday: int
        -_shift_type: str
        -_required_doctors_count: int
        -_required_qualifications: dict
        +are_qualifications_satisfied(assigned_doctors: list) bool
    }

    class HospitalScenario {
        -_hospital_name: str
        -_total_days: int
        -_doctors: list
        -_shift_slots: list
        -_rules: list
        +get_doctor_index(doctor_name: str) int
        +get_slot(slot_index: int) ShiftSlot
    }

    class Schedule {
        -_assignments: tuple
        +calculate_doctor_statistics(scenario: HospitalScenario) list
        +format_for_doctors(scenario: HospitalScenario) str
        +to_dictionary(scenario: HospitalScenario) dict
    }

    class SchedulingRuleInterface {
        +is_doctor_allowed_on_slot(doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) bool
        +is_partial_valid(assignments: list, slot_index: int, scenario: HospitalScenario) bool
        +is_complete_valid(assignments: list, scenario: HospitalScenario) bool
        +describe() str
    }

    class BaseRule {
        +is_doctor_allowed_on_slot(doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) bool
        +is_complete_valid(assignments: list, scenario: HospitalScenario) bool
    }

    class RuleFactory {
        +create_rule(rule_data: dict)$ SchedulingRuleInterface
    }

    class SequentialSolver {
        -_scenario: HospitalScenario
        +check_feasibility() tuple
        +generate_prefixes(target_count: int, max_depth) tuple
        +search_from_prefix(prefix: list, start_slot: int, on_solution) int
        +solve(limit_count, max_stored: int) tuple
    }

    class WorkerProcess {
        -_index: int
        -_channels: dict
        +run()
    }

    class ParallelCoordinator {
        -_status: str
        -_workers: list
        +configure(scenario: HospitalScenario, worker_count: int, mode: str)
        +start() bool
        +pause() bool
        +resume() bool
        +restart() bool
        +stop() bool
        +get_status() dict
    }

    class ConsoleApp {
        +run()
    }

    HospitalScenario *-- Doctor
    HospitalScenario *-- ShiftSlot
    HospitalScenario *-- SchedulingRuleInterface
    SchedulingRuleInterface <|-- BaseRule
    RuleFactory ..> SchedulingRuleInterface : creates
    SequentialSolver --> HospitalScenario
    SequentialSolver ..> Schedule : builds
    WorkerProcess --> SequentialSolver
    ParallelCoordinator *-- WorkerProcess
    ConsoleApp --> ParallelCoordinator
```

### 3.3 UML komponentový a deployment diagram (Deployment & Component Diagram)

```mermaid
flowchart TB
    subgraph HOST["Školní PC (Windows OS - Vícejádrový procesor, bez IDE)"]
        subgraph MAIN["Hlavní OS proces (src/main.py)"]
            UI["ConsoleController + InputReader (Hlavní vlákno)"]
            COORD["ParallelCoordinator"]
            SUP["SupervisorThread (Dohled TIMEOUT a sběr výsledků)"]
        end

        subgraph IPC["Meziprocesová paměť a roury OS (multiprocessing)"]
            QUEUES["task_queue / result_queue (Queue)"]
            EVENTS["run_event / stop_event (Event)"]
            SHMEM["found_count (64bit Value+Lock) / Telemetrie (Array)"]
        end

        subgraph WORKERS["Fyzicky paralelní OS procesy (metoda spawn)"]
            W1["WorkerProcess 1 (Jádro CPU 1)"]
            W2["WorkerProcess 2 (Jádro CPU 2)"]
            WP["WorkerProcess P (Jádro CPU P)"]
        end

        subgraph FS["Lokální souborový systém"]
            LOCK["lock.dat (Binární zámek 0x00 / 0xFF)"]
            CFG["config/*.json (Scénáře a nastavení)"]
            LOGS["logs/activity_*.log (Crash-safe log s flush)"]
            OUT["output/*.txt, *.csv, *.json (Rozpisy)"]
        end
    end

    UI --> COORD
    COORD --> SUP
    COORD --> QUEUES
    COORD --> EVENTS
    COORD --> SHMEM
    QUEUES --> W1
    QUEUES --> W2
    QUEUES --> WP
    W1 --> SHMEM
    W2 --> SHMEM
    WP --> SHMEM
    EVENTS --> W1
    EVENTS --> W2
    EVENTS --> WP
    MAIN --> LOCK
    UI --> CFG
    UI --> OUT
    MAIN --> LOGS
    WORKERS --> LOGS
```

---

## 4. Popis běhu aplikace (Behaviorální UML diagramy)

### 4.1 Stavový diagram výpočetního koordinátoru (UML State Diagram)

```mermaid
stateDiagram-v2
    [*] --> IDLE : Spuštění aplikace (čeká na pokyn)
    IDLE --> INFEASIBLE : START (konflikt pravidel nebo nedostatek personálu)
    IDLE --> RUNNING : START (vytvořeny prefixy a spuštěny WorkerProcess)
    RUNNING --> PAUSED : PAUSE (run_event.clear -> workeři spí na wait)
    PAUSED --> RUNNING : RESUME (run_event.set -> workeři pokračují)
    RUNNING --> COMPLETED : Vyčerpány všechny úlohy nebo dosažen LIMIT N
    RUNNING --> TIMEOUT : Vypršel aktivní čas TIMEOUT X
    RUNNING --> STOPPED : STOP / EXIT (stop_event.set)
    PAUSED --> STOPPED : STOP / EXIT (stop_event.set + run_event.set)
    COMPLETED --> RUNNING : RESTART / nový START
    TIMEOUT --> RUNNING : RESTART / nový START
    STOPPED --> RUNNING : RESTART / nový START
    INFEASIBLE --> RUNNING : Úprava scénáře a nový START
    STOPPED --> [*] : EXIT (uvolnění lock.dat)
    IDLE --> [*] : EXIT (uvolnění lock.dat)
```

### 4.2 Sekvenční diagram paralelního výpočtu, pauzy a ukončení (UML Sequence Diagram)

```mermaid
sequenceDiagram
    actor User as Uživatel
    participant UI as ConsoleController
    participant Coord as ParallelCoordinator
    participant Sup as SupervisorThread
    participant W as WorkerProcess (1..P)

    User->>UI: Volba 1 (START)
    UI->>Coord: configure(...) + start()
    Coord->>Coord: check_feasibility() + generate_prefixes()
    Coord->>W: Naplnění task_queue prefixy + P tokenů None, worker.start()
    Coord->>Sup: Spuštění dohledového a sběrného vlákna
    Coord-->>UI: Návrat řízení (konzole zůstává interaktivní)

    loop Paralelní prohledávání podstromů
        W->>W: task_queue.get() -> search_from_prefix()
        W->>Coord: Dávková/atomická aktualizace Value(found_count) + result_queue.put()
        Sup->>Coord: Průběžné odebírání z result_queue do paměti
    end

    User->>UI: Volba 3 (PAUSE)
    UI->>Coord: pause() -> run_event.clear()
    W->>W: run_event.wait() (0 % CPU, stav POZASTAVEN)

    User->>UI: Volba 2 (STATUS)
    UI->>Coord: get_status() (O(1) čtení ze sdílených Array a Value)
    Coord-->>User: Výpis stavu všech WorkerProcess

    User->>UI: Volba 4 (RESUME)
    UI->>Coord: resume() -> run_event.set()
    W->>W: Probuzení z wait() a pokračování v podstromu

    Sup->>W: Po vyčerpání fronty nebo LIMIT/TIMEOUT -> join() a uzavření front
```

### 4.3 Aktivitní diagram rozdělení stavového prostoru a ořezávání (UML Activity Diagram)

```mermaid
flowchart TD
    A["Zahájení výpočtu (START)"] --> B{"Předběžná kontrola proveditelnosti a sporu pravidel"}
    B -- "Selhala (např. R5X)" --> C["Stav INFEASIBLE + výpis konfliktního dne/lékaře"]
    B -- "Prošla" --> D["BFS rozvětvení prvních směn na disjunktní prefixy"]
    D --> E["Vložení prefixů + P tokenů None do task_queue"]
    E --> F["Každý WorkerProcess odebere unikátní prefix"]
    F --> G{"Je token None nebo nastaven stop_event?"}
    G -- "Ano" --> H["Zápis zbylých čítačů, stav DOKONČEN, ukončení procesu"]
    G -- "Ne" --> I["DFS backtracking další neobsazené směny"]
    I --> J{"Splňuje kombinace atestace a is_partial_valid všech pravidel?"}
    J -- "Ne (oříznutí větve)" --> K["Okamžitý návrat zpět (backtrack)"]
    J -- "Ano" --> L{"Jsou obsazeny všechny směny období?"}
    L -- "Ne" --> I
    L -- "Ano" --> M["Započtení řešení (při LIMIT N kontrola zastavení)"]
    M --> K
    K --> F
```

---

## 5. Rozhraní, meziprocesová komunikace (IPC) a závislosti

### 5.1 Meziprocesová komunikace a synchronizační primitiva
Protože v CPythonu mechanismus **GIL** (Global Interpreter Lock) nedovoluje vláknům (`threading`) vykonávat Python bytecode paralelně na více jádrech, je výpočetní jádro postaveno na modulu `multiprocessing`:

| Primitivum | Typ | Účel a synchronizační záruka |
| :--- | :--- | :--- |
| `task_queue` | `multiprocessing.Queue` | Fronta disjunktních počátečních prefixů `(task_id, prefix)` zakončená `P` sentinely `None`. Zajišťuje vyvažování zátěže a 100% absenci duplicitní práce mezi procesy. |
| `result_queue` | `multiprocessing.Queue` | Přenos nalezených rozpisů z pracovních procesů do `SupervisorThread`. Průběžné vyprazdňování zabraňuje zaplnění OS roury a deadlocku při `join()`. |
| `run_event` | `multiprocessing.Event` | Řízení `PAUSE` (`clear()`) a `RESUME` (`set()`). Čekající procesy volají blokující `wait()`, takže během pauzy nespotřebovávají procesorový čas. |
| `stop_event` | `multiprocessing.Event` | Okamžité čisté zastavení všech procesů při příkazu `STOP`, `EXIT`, dosažení `LIMIT N` nebo `TIMEOUT X`. |
| `found_count` | `multiprocessing.Value("q")` | 64bitové sdílené počítadlo všech nalezených řešení (zvládá miliardy rozpisů bez přetečení 32bitového typu `int`). V režimu `LIMIT N` je každá inkrementace pod zámkem `get_lock()`; po naplnění ukládací kapacity v režimu `UNLIMITED`/`TIMEOUT` procesy sčítají dávkově po 256 řešeních, čímž eliminují soupeření jader o kernelový zámek. |
| `stored_count`, `completed_tasks_count` | `multiprocessing.Value("i")` | Sdílená počítadla uložených rozpisů a dokončených prefixových úloh. |
| `worker_states`, `worker_pids`, `worker_current_task`, `worker_visited_nodes`, `worker_found_schedules` | `multiprocessing.Array` | Sdílená pole v C-paměti pro okamžitou telemetrii (`STATUS`) v čase `O(1)`. Každý proces zapisuje výhradně na svůj vlastní index `worker_index`. |
| `write_lock` | `multiprocessing.Lock` | Chrání souběžný zápis řádků do crash-safe logovacího souboru napříč procesy i vlákny. |

### 5.2 Závislosti a použité knihovny
- **Knihovny třetích stran pro běh aplikace:** **Žádné (0 externích závislostí).**
- **Standardní knihovna Pythonu 3 (testováno na Python 3.13):** `os`, `sys`, `time`, `datetime`, `json`, `shutil`, `multiprocessing`, `threading`, `queue`, `unittest`.
- **Vývojový nástroj pro měření pokrytí testů:** `coverage` (verze `7.17`, volitelný jen pro vývojáře).

---

## 6. Právní a licenční aspekty

- Projekt je originálním autorským školním dílem vytvořeným pro výukové účely na **SPŠE Ječná**.
- Zdrojový kód je poskytován pod licencí **MIT** (plné znění v kořenovém souboru [`LICENSE`](../LICENSE)).
- **Právní vyloučení odpovědnosti:** Modelová pravidla plánování lékařských směn v ukázkových konfiguracích slouží k demonstraci paralelních algoritmů; nenahrazují závazné pracovněprávní předpisy (zákoník práce) ani interní směrnice zdravotnických zařízení.

---

## 7. Konfigurace aplikace

### 7.1 Běhová konfigurace (`config/app_settings.json`)

| Klíč | Typ | Přípustné hodnoty | Význam |
| :--- | :--- | :--- | :--- |
| `worker_count` | `int` | `1 .. 64` (výchozí `4`) | Počet paralelních výpočetních procesů (`WorkerProcess`). |
| `mode` | `str` | `"UNLIMITED"`, `"LIMIT"`, `"TIMEOUT"` | Režim zastavení vyhledávání rozpisů. |
| `limit_count` | `int` | `>= 1` (výchozí `10`) | Hledaný počet přípustných rozpisů `N` v režimu `"LIMIT"`. |
| `timeout_seconds` | `float` | `> 0.0` (výchozí `15.0`) | Maximální aktivní doba výpočtu `X` v sekundách v režimu `"TIMEOUT"`. |
| `max_stored_schedules` | `int` | `>= 1` (výchozí `100`) | Maximální počet kompletních rozpisů uchovávaných v RAM pro zobrazení a export. |
| `default_scenario` | `str` | relativní cesta k `.json` | Výchozí soubor scénáře načtený po startu programu. |

### 7.2 Konfigurace scénáře nemocnice a pravidel (`config/*.json`)
- `hospital_name` (`str`) – název nemocnice či oddělení,
- `total_days` (`int >= 1`) – počet plánovaných dnů,
- `start_weekday` (`int 0..6`) – den v týdnu prvního dne (`0` = Pondělí až `6` = Neděle),
- `weekday_day_doctors`, `weekend_day_doctors`, `weekday_night_doctors`, `weekend_night_doctors` (`int >= 0`) – požadované počty lékařů na směnách,
- `day_qualifications`, `night_qualifications` (`dict`) – slovník minimálních počtů atestací na směně, např. `{"chirurgie": 1}`,
- `slot_overrides` (`list`) – volitelné přepisy kapacity nebo atestací pro konkrétní `day_index` a `shift_type`,
- `doctors` (`list`) – objekty `{"name": str, "qualifications": [str, ...], "preferred_shift_type": "DAY"|"NIGHT"|"ANY"}`,
- `rules` (`list`) – pole pravidel s klíčem `"type"` z 6 podporovaných typů (`MAX_ONE_SHIFT_PER_DAY`, `REST_AFTER_NIGHT`, `MAX_CONSECUTIVE`, `DOCTOR_AVAILABILITY`, `SHIFT_COUNT_LIMIT`, `DOCTOR_PAIR`).

---

## 8. Instalace, spuštění a návod k použití

1. Naklonujte nebo rozbalte projekt na cílové školní PC:
   ```bat
   git clone https://github.com/cqeta1564/NCKaP.git
   cd NCKaP
   ```
2. Spusťte aplikaci zcela bez IDE dvojklikem na **`bin\run.bat`** (případně příkazem `python src\main.py`).
3. **Zadání slovní úlohy a interaktivní řízení:**
   - Přes **`[9]`** načtete připravený scénář z `config/` nebo volbou **`[0]`** živě znovu načtete upravený aktivní JSON soubor i během běžícího výpočtu s nabídkou okamžitého restartu.
   - Přes **`[10]`** zobrazíte posledních 20 záznamů z crash-safe logu procesů a vláken.
   - Přes **`[8]`** nastavíte počet procesů a režim (`UNLIMITED`, `LIMIT`, `TIMEOUT`).
   - Přes **`[1] START`**, **`[2] STATUS`**, **`[3] PAUSE`**, **`[4] RESUME`**, **`[5] RESTART`**, **`[6] STOP`** a **`[0] EXIT`** plně řídíte paralelní výpočet.
   - Přes **`[7]`** zobrazíte kalendářní rozpis pro lékaře a uložíte jej do `output/rozpis.txt`.
4. Stručný přehled příkazů obsahuje kořenový soubor [`README.md`](../README.md).

---

## 9. Chybové stavy a postupy jejich řešení

| Chybový stav / situace | Způsob detekce a chování aplikace | Postup řešení pro uživatele |
| :--- | :--- | :--- |
| **Souběžné spuštění druhé instance (`lock.dat` obsahuje `0xFF`)** | `InstanceLock.acquire()` detekuje bajt `0xFF`, vypíše varování a ukončí duplicitní spuštění s návratovým kódem `1`. | Pracujte v již otevřené instanci. Pokud zámek zůstal po pádu OS, spusťte `bin\run.bat --unlock`. |
| **Neplatný vstup z klávesnice** | `InputReader` zachytí `ValueError` nebo číslo mimo rozsah v `try / except` smyčce a vyzve k novému zadání. | Zadejte hodnotu v požadovaném typu a rozsahu. |
| **Poškozený JSON nebo neexistující lékař v pravidle** | `ConfigLoader` vyhodí popisnou výjimku, kterou UI zachytí bez pádu aplikace a ponechá předchozí platný scénář. | Opravte syntaktickou chybu nebo jméno lékaře v JSON souboru. |
| **Protichůdná pravidla nebo nedostatek personálu** | `SequentialSolver.check_feasibility()` odhalí neřešitelný den, chybějící atestaci i spor mezi dovolenou a minimem směn před spuštěním procesů (`INFEASIBLE`). `check_ethical_warnings()` vypíše etická varování. | Upravte pravidla dostupnosti, snižte požadované minimum nebo upravte kapacitu směny. |
| **Pád / restart OS uprostřed výpočtu** | Každý záznam v `logs/activity_*.log` je ihned zapsán na disk voláním `flush()`, takže nedojde ke ztrátě dat v RAM bufferu. | Spusťte `bin\run.bat --unlock` a pomocí volby `[11]` zobrazte poslední události všech PID před výpadkem. |

---

## 10. Ověření, testování a validace

### 10.1 Automatizované unit a integrační testy (`unittest`) a pokrytí (`coverage`)
Sada automatizovaných testů v souboru `/test/test_all.py` (spouštěná přes `bin\run_tests.bat`) pokrývá doménový model, rozhraní `SchedulingRuleInterface`, všech 6 typů pravidel, paralelní vyřešení všech 5 vzorových scénářů `VO1`–`R5X`, synchronizaci (`UNLIMITED`, `LIMIT`, `TIMEOUT`, `PAUSE`/`RESUME`, `STOP`, `INFEASIBLE`), binární zámek `lock.dat`, crash-safe log i konzolové rozhraní s celkovým pokrytím **81 %** (`model` 96 %, `engine` 82 %, `solver` 80 %) nad **602 výkonnými příkazy** v `src/`.

### 10.2 Výsledky ověření na všech 5 referenčních scénářích

| Scénář | Nastavený režim | Výsledek aplikace | Ověření správnosti |
| :--- | :--- | :--- | :--- |
| **VO1** (2 lékaři, 2 dny) | `UNLIMITED` | Nalezeny **přesně 4** unikátní rozpisy (`< 0,01 s`) | Matematický důkaz úplnosti: $2 \times 2 = 4$ kombinace. |
| **VT2** (5 lékařů, 7 dnů, dostupnost, min/max, po noční) | `UNLIMITED` | Nalezeno **přesně 4 066 278** přípustných rozpisů (prohledáno `10 586 292` uzlů paralelně na všech jádrech CPU bez duplicit) | Každý nalezený rozpis 100% splňuje všech 7 pravidel scénáře. |
| **VU3** (8 lékařů, chirurgie, dohled, zákaz dvojice) | `LIMIT 10` | Nalezeno **10 unikátních** přípustných rozpisů (`< 0,05 s`) | Na každé směně $\ge 1$ chirurg, David vždy s Adamem/Gabrielou, Barbora nikdy s Cyrilem. |
| **O4V** (10 lékařů, 28 dnů / 4 týdny, dovolená, preference) | `LIMIT 1` | Nalezen platný čtyřtýdenní rozpis (`< 0,05 s`) | Dodržena dovolená Adama, výjimka posledního pondělí Barbory, max. 8 směn Davida i týdenní denní směny Hany. |
| **R5X** (6 lékařů, v pátek 4 chybí) | `UNLIMITED` | Stav `INFEASIBLE` (**0 rozpisů**, `< 0,001 s`) | Den 5 (Pátek) vyžaduje 4 různé lékaře, dostupní jsou pouze 2. |

---

## 11. Přehled verzí a známá omezení (Issues & Limitations)

### 11.1 Historie verzí
- `v0.1.0` – Doménový model nemocnice, lékařů, směn a rozpisů + unit testy modelu.
- `v0.2.0` – Rozhraní `SchedulingRuleInterface`, 6 skládatelných pravidel a továrna `RuleFactory`.
- `v0.3.0` – Generátor kombinací (`yield`) a sekvenční backtracking řešič s ořezáváním.
- `v0.4.0` – Fyzicky paralelní `WorkerProcess`, `ParallelCoordinator`, synchronizační primitiva a crash-safe `ActivityLogger`.
- `v0.5.0` – Binární zámek `lock.dat`, JSON konfigurace `VO1`–`R5X`, exportéry `TXT/CSV/JSON`, konzolové UI a `.bat` skripty.
- `v1.0.0` – Kompletní dokumentace, UML diagramy a měření pokrytí testy.
- `v1.1.0` – Živá změna požadavků za běhu výpočtu, detekce protichůdných/neetických pravidel, 64bitové dávkové čítače řešení a živé sledování postupu.
- `v1.2.0` – Refaktoring a zeštíhlení kódu (odstranění duplicit, živé znovunačtení JSON).
- `v1.3.0` – Zjednodušení na 6 modulů v `src/` a 2 testovací soubory v `test/`.
- `v1.4.0` – Minimalistická 6modulová podoba a sjednocené testy v `test/test_all.py`.
- `v1.5.0` – Přepis do přímočarého Pythonu bez `lambda`, comprehensions a vnořených funkcí.
- `v1.6.0` – Zmenšení na 6 modulů a 771 výkonných příkazů.
- `v1.7.0` – Zjednodušení do 4 modulů v `src/`.
- `v1.8.0` – Finální nejkompaktnější verze: sloučení 6 tříd pravidel do `HospitalRule(SchedulingRuleInterface)` – celý repozitář má 696 řádků čistého kódu (765 neprázdných řádků; 602 výkonných příkazů v `src/`), 81 % pokrytí, 0 `lambda` a 0 comprehensions.

### 11.2 Známá omezení aplikace
1. **Exponenciální velikost stavového prostoru v režimu `UNLIMITED`:** U velkých nemocnic (např. 10 lékařů na 28 dnů) existují miliardy platných rozpisů, takže úplné prohledání celého prostoru v režimu `UNLIMITED` není v reálném čase dokončitelné – k tomu slouží režimy `LIMIT N` a `TIMEOUT X`.
2. **Omezení ukládání plných objektů v RAM (`max_stored_schedules`):** Pro ochranu paměti a IPC rour při milionech řešení ukládá aplikace do RAM prvních `max_stored_schedules` plných rozpisů, zatímco 64bitové počítadlo `found_count` přesně spočítá všechna nalezená řešení.
3. **Heuristická povaha měkkých preferencí:** Nezávazné preference řadí kandidáty při větvení (takže nalezené rozpisy přirozeně preferují přání lékařů), nehledají však globální numerické optimum přes všechny miliardy rozpisů.

---

## 12. Struktura databáze

Aplikace **nevyužívá relační ani jinou databázi** (neobsahuje tedy E-R model ani SQL skripty); veškerá konfigurace, logování a exporty jsou řešeny souborově pro bezproblémový přenos a spuštění na školním PC bez databázového serveru.

---

## 13. Síťová komunikace

Aplikace **nevyužívá síťovou komunikaci**, neotevírá žádné TCP/UDP porty a nevyžaduje připojení k internetu ani úpravu nastavení proxy serveru na školním PC. Veškerá komunikace probíhá lokálně mezi procesy téhož počítače.

---

## 14. Externí služby, hardware a software

Aplikace nevyžaduje žádný externí serverový software ani speciální hardware. Pro plné využití fyzického paralelismu postačuje běžné vícejádrové PC s operačním systémem Windows (nebo Linux/macOS) a nainstalovaným interpretem Python 3.8+.

---

## 15. Specifikace datových formátů pro import a export

- **Import scénáře (`config/*.json`, UTF-8):** Povinné položky kořenového JSON objektu jsou `hospital_name` (`str`), `total_days` (`int >= 1`) a neprázdné pole `doctors` (každý objekt má povinný klíč `name`). Nepovinné položky (`start_weekday`, kapacity směn, `day_qualifications`, `night_qualifications`, `slot_overrides`, `rules`) mají definované výchozí hodnoty a podléhají typové i doménové validaci při načtení.
- **Export rozpisů (`output/*.txt`, `*.csv`, `*.json`, UTF-8):**
  - `TXT` – lidsky čitelný kalendář směn po dnech + statistika služeb každého lékaře,
  - `CSV` – tabulka oddělená středníkem `;` se sloupci `Rozpis_cislo;Den_cislo;Den_v_tydnu;Denni_smena;Nocni_smena`,
  - `JSON` – strukturovaný objekt s klíči `hospital_name`, `exported_schedules_count` a `schedules`.
- **Crash-safe log (`logs/activity_*.log`, UTF-8):** Řádkový záznam `YYYY-MM-DD HH:MM:SS.mmm | PID=<int> | <aktér> | <událost> | <popis>` zapisovaný pod zámkem `multiprocessing.Lock` s okamžitým `flush()`.

---

## 16. Forma a umístění dokumentace

Tato kompletní projektová dokumentace je v souladu s pravidly předmětu zpracována **v jednom uceleném souboru formátu Markdown** na cestě `doc/documentation.md` (s doprovodným stručným návodem ke spuštění v kořenovém `README.md`).

"""
Mazda CX-7 2007–2008 2.4 — консольная диагностика через ELM327 (OBD-II).

Требования:
  - Python 3.9+
  - Адаптер ELM327 (USB или Bluetooth, как COM-порт в Windows)
  - Библиотека: python-OBD

Установка:
  pip install obd

Запуск (варианты):
  python mazda_cx7_obd_diagnostic.py
  python mazda_cx7_obd_diagnostic.py --port COM5
  python mazda_cx7_obd_diagnostic.py --port COM5 --baud 38400
  python mazda_cx7_obd_diagnostic.py --watch 1.0

Примечания:
  - Большинство кодов и PID'ов стандартные OBD-II (не только Mazda).
  - Для расширенной диагностики “по-маздовски” нужны фирменные протоколы/IDS,
    но базовые DTC/датчики обычно доступны через ELM327.

Примеры вывода (укорочено), типичные случаи для CX-7:

1) Пропуски зажигания:
    P0300: Обнаружены случайные/множественные пропуски зажигания (critical)
      - Возможные причины:
        * Свечи зажигания/катушки ...
        * Подсос воздуха ...
      - Рекомендации:
        * Сразу избегайте высокой нагрузки/оборотов ...

2) Проблемы MAF:
    P0101: MAF: диапазон/производительность ... (warn)
      - Возможные причины:
        * Загрязнение MAF
        * Подсос воздуха после MAF
      - Рекомендации:
        * Проверьте герметичность впуска ...

3) EGR (часто проявляется как “недостаточный поток”):
    P0401: EGR: недостаточный поток рециркуляции (warn)
      - Возможные причины:
        * Закоксован клапан/каналы EGR
      - Рекомендации:
        * Проверить/очистить EGR и каналы, вакуум/управление (если применимо)

4) ДПКВ/ДПРВ (коленвал/распредвал):
    P0335: Датчик положения коленвала (CKP): неисправность цепи (critical)
      - Возможные причины:
        * Датчик CKP / проводка / зазор / загрязнение
      - Рекомендации:
        * Проверить разъем/проводку, питание/массу, осциллограмму при возможности

5) TPS (дроссель):
    P0121: TPS: диапазон/производительность (warn)
      - Возможные причины:
        * Датчик/узел дросселя, проводка, загрязнение дросселя
      - Рекомендации:
        * Проверить разъем, выполнить очистку дросселя и адаптацию (если требуется)
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from typing import Iterable

# Имя файла лога в текущей директории запуска скрипта.
LOG_FILE = "mazda_dtc_log.txt"


def log_to_file(content: str) -> None:
    """
    Записываем текст в лог (append mode), добавляя отметку времени.
    История сохраняется между запусками.
    """
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    log_path = os.path.abspath(LOG_FILE)
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n[{ts}] {content}\n")
    except Exception as e:  # pragma: no cover
        # Не “роняем” диагностику из-за проблем записи на диск.
        print(f"Предупреждение: не удалось записать лог в {log_path!r}: {e}")

# На Windows кодировка вывода в терминал иногда не UTF-8 (особенно в старых консолях).
# Это приводит к “кракозябрам” в русских сообщениях. Пытаемся мягко переключить вывод на UTF-8.
try:  # pragma: no cover
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass

try:
    import obd  # python-OBD (pip install obd)
    from obd import OBDStatus
except Exception as e:  # pragma: no cover
    print("Не удалось импортировать библиотеку python-OBD.")
    print("Установите её командой: pip install obd")
    print(f"Ошибка импорта: {e}")
    raise


# --- Короткие структуры для удобного вывода ---

@dataclass(frozen=True)
class DTCInfo:
    code: str
    title: str
    possible_causes: list[str]
    severity: str  # "info" | "warn" | "critical"
    recommendations: list[str]


# --- Справочник частых/критичных кодов (можно дополнять по мере необходимости) ---
# Важно: текст — практический, “в полевых условиях”, а не идеальный сервис-мануал.

DTC_KB: dict[str, DTCInfo] = {
    # Пропуски зажигания
    "P0300": DTCInfo(
        code="P0300",
        title="Обнаружены случайные/множественные пропуски зажигания",
        possible_causes=[
            "Свечи зажигания/катушки (пробой, износ, неверный зазор)",
            "Подсос воздуха (впуск, вакуумные шланги, прокладки)",
            "Проблемы с топливом (давление, насос, фильтр, форсунки)",
            "Неверные показания MAF/MAP, бедная/богатая смесь",
            "Низкая компрессия/механические проблемы двигателя",
        ],
        severity="critical",
        recommendations=[
            "Сразу избегайте высокой нагрузки/оборотов, чтобы не перегреть катализатор.",
            "Проверьте свечи и катушки, особенно если пропуски под нагрузкой.",
            "Проверьте подсос воздуха (дым-тест), состояние патрубков впуска.",
            "Проверьте давление топлива и коррекции смеси (STFT/LTFT).",
        ],
    ),
    "P0301": DTCInfo(
        code="P0301",
        title="Пропуски зажигания в цилиндре 1",
        possible_causes=[
            "Свеча/катушка цилиндра 1",
            "Форсунка цилиндра 1",
            "Подсос воздуха локально по впуску",
            "Компрессия цилиндра 1",
        ],
        severity="critical",
        recommendations=[
            "Поменяйте местами катушку/свечу с соседним цилиндром и посмотрите, “переедет” ли код.",
            "Проверьте форсунку (питание, сопротивление, качество распыла).",
        ],
    ),
    "P0302": DTCInfo(
        code="P0302",
        title="Пропуски зажигания в цилиндре 2",
        possible_causes=["Свеча/катушка цилиндра 2", "Форсунка цилиндра 2", "Компрессия цилиндра 2"],
        severity="critical",
        recommendations=["Сделайте swap-тест катушки/свечи, проверьте форсунку и компрессию."],
    ),
    "P0303": DTCInfo(
        code="P0303",
        title="Пропуски зажигания в цилиндре 3",
        possible_causes=["Свеча/катушка цилиндра 3", "Форсунка цилиндра 3", "Компрессия цилиндра 3"],
        severity="critical",
        recommendations=["Сделайте swap-тест катушки/свечи, проверьте форсунку и компрессию."],
    ),
    "P0304": DTCInfo(
        code="P0304",
        title="Пропуски зажигания в цилиндре 4",
        possible_causes=["Свеча/катушка цилиндра 4", "Форсунка цилиндра 4", "Компрессия цилиндра 4"],
        severity="critical",
        recommendations=["Сделайте swap-тест катушки/свечи, проверьте форсунку и компрессию."],
    ),
    # Лямбда/смесь
    "P0130": DTCInfo(
        code="P0130",
        title="Неисправность цепи датчика O2 (Bank 1 Sensor 1)",
        possible_causes=[
            "Датчик O2 (перед катализатором) неисправен/старый",
            "Подсос воздуха/утечки выхлопа до датчика",
            "Проводка/разъем (коррозия, обрыв, короткое)",
        ],
        severity="warn",
        recommendations=[
            "Проверьте разъем и проводку датчика, особенно возле выпускного коллектора.",
            "Проверьте утечки выхлопа до датчика и подсосы воздуха во впуске.",
        ],
    ),
    "P0133": DTCInfo(
        code="P0133",
        title="Медленный отклик датчика O2 (Bank 1 Sensor 1)",
        possible_causes=["Старый датчик O2", "Загрязнение датчика (масло/антифриз)", "Проблемы смеси/подсосы"],
        severity="warn",
        recommendations=["Проверьте коррекции топлива и утечки; часто помогает замена B1S1."],
    ),
    "P0171": DTCInfo(
        code="P0171",
        title="Слишком бедная смесь (Bank 1)",
        possible_causes=[
            "Подсос воздуха после MAF",
            "Загрязненный/неисправный MAF",
            "Низкое давление топлива, засор фильтра/сетки, слабый насос",
            "Подсос/утечки вакуума",
        ],
        severity="warn",
        recommendations=[
            "Проверьте патрубки впуска и вакуумные линии на подсос.",
            "Посмотрите STFT/LTFT: если сильно в плюс — ищите подсос/топливо.",
            "Проверьте/почистите MAF специализированным очистителем (не карбклинером).",
        ],
    ),
    "P0172": DTCInfo(
        code="P0172",
        title="Слишком богатая смесь (Bank 1)",
        possible_causes=[
            "Заливает форсунка/высокое давление топлива",
            "MAF завышает расход",
            "Низкая эффективность датчика O2 / проблемы с обратной связью",
        ],
        severity="warn",
        recommendations=[
            "Посмотрите STFT/LTFT: если сильно в минус — проверьте давление топлива и форсунки.",
            "Проверьте показания MAF на холостом ходу и при 2500 об/мин.",
        ],
    ),
    # MAF
    "P0101": DTCInfo(
        code="P0101",
        title="MAF: диапазон/производительность (неправдоподобный сигнал)",
        possible_causes=[
            "Загрязнение MAF",
            "Подсос воздуха после MAF",
            "Негерметичный впуск/патрубки/хомуты",
            "Проблемы питания/массы датчика",
        ],
        severity="warn",
        recommendations=[
            "Проверьте герметичность впуска после MAF и затяжку хомутов.",
            "Почистите MAF специальным очистителем, проверьте разъем/проводку.",
        ],
    ),
    "P0102": DTCInfo(
        code="P0102",
        title="MAF: низкий уровень сигнала",
        possible_causes=["Обрыв/плохой контакт", "Неисправный MAF", "Неправильная проводка/масса"],
        severity="warn",
        recommendations=["Проверьте разъем, питание/массу MAF, затем сам датчик."],
    ),
    "P0103": DTCInfo(
        code="P0103",
        title="MAF: высокий уровень сигнала",
        possible_causes=["Короткое на питание", "Неисправный MAF", "Сильные подсосы/нештатный впуск"],
        severity="warn",
        recommendations=["Проверьте проводку/разъем MAF и впуск на нештатные изменения."],
    ),
    # EGR (рециркуляция выхлопных газов)
    "P0400": DTCInfo(
        code="P0400",
        title="EGR: неисправность системы рециркуляции (общая)",
        possible_causes=[
            "Закоксован EGR/каналы, заклинивание клапана",
            "Проблемы управления EGR (вакуум/соленоид/электропривод — зависит от комплектации)",
            "Подсос воздуха/утечки, влияющие на диагностику EGR",
        ],
        severity="warn",
        recommendations=[
            "Проверить работу клапана EGR и чистоту каналов (закоксовка — частая причина).",
            "Проверить управляющий контур EGR (разъем, проводка, вакуумные линии/соленоид, если есть).",
        ],
    ),
    "P0401": DTCInfo(
        code="P0401",
        title="EGR: недостаточный поток рециркуляции",
        possible_causes=[
            "Закоксованы каналы EGR/впуск, ограничение проходного сечения",
            "Клапан EGR не открывается (заклинил/не управляется)",
            "Проблемы вакуумного управления/соленоида (если применимо)",
        ],
        severity="warn",
        recommendations=[
            "Проверить/очистить клапан EGR и каналы (нагар во впуске часто провоцирует P0401).",
            "Проверить, что клапан реально открывается по команде (электрика/вакуум).",
        ],
    ),
    "P0402": DTCInfo(
        code="P0402",
        title="EGR: чрезмерный поток рециркуляции",
        possible_causes=[
            "Клапан EGR заклинил в приоткрытом положении",
            "Неверное управление EGR (датчик/проводка/ЭБУ)",
        ],
        severity="warn",
        recommendations=[
            "Проверить, не завис ли EGR приоткрытым (часто вызывает нестабильный холостой ход).",
            "Проверить управление/проводку EGR.",
        ],
    ),
    # Дроссель / TPS (Throttle Position Sensor)
    "P0120": DTCInfo(
        code="P0120",
        title="TPS: неисправность цепи датчика положения дросселя (A)",
        possible_causes=[
            "Неисправен датчик/узел дросселя (ETC)",
            "Проблема проводки/разъема (обрыв, короткое, коррозия)",
        ],
        severity="warn",
        recommendations=[
            "Проверить разъем и проводку дроссельного узла, питание/массу.",
            "Проверить показания THROTTLE_POS в реальном времени: скачки/провалы — признак проблемы.",
        ],
    ),
    "P0121": DTCInfo(
        code="P0121",
        title="TPS: диапазон/производительность (A)",
        possible_causes=[
            "Загрязнен дроссельный узел, некорректная адаптация",
            "Неисправен датчик/привод дросселя",
            "Проблемы проводки/разъема",
        ],
        severity="warn",
        recommendations=[
            "Очистить дроссельный узел (без повреждения покрытия) и выполнить адаптацию (если требуется по процедуре).",
            "Проверить разъем/проводку и стабильность THROTTLE_POS.",
        ],
    ),
    "P0122": DTCInfo(
        code="P0122",
        title="TPS: низкий уровень сигнала (A)",
        possible_causes=["Обрыв/плохой контакт", "Неисправен датчик/узел дросселя", "Проблемы массы/питания"],
        severity="warn",
        recommendations=["Проверить проводку/разъем, питание/массу; затем диагностика узла дросселя."],
    ),
    "P0123": DTCInfo(
        code="P0123",
        title="TPS: высокий уровень сигнала (A)",
        possible_causes=["Короткое на питание", "Неисправен датчик/узел дросселя", "Проблемы проводки"],
        severity="warn",
        recommendations=["Проверить проводку/разъем TPS/дросселя, исключить короткое на +5В."],
    ),
    # Коленвал / распредвал (CKP/CMP) — часто дает перебои/глохнет/плохой запуск
    "P0335": DTCInfo(
        code="P0335",
        title="Датчик положения коленвала (CKP): неисправность цепи",
        possible_causes=[
            "Неисправен датчик CKP",
            "Повреждение проводки/разъема (особенно у двигателя/вибрации)",
            "Проблемы с зазором/загрязнение металлической стружкой",
        ],
        severity="critical",
        recommendations=[
            "Если двигатель глохнет/не заводится — начните с проверки CKP и проводки.",
            "Проверить разъем/питание/массу, при возможности снять осциллограмму сигнала CKP.",
        ],
    ),
    "P0336": DTCInfo(
        code="P0336",
        title="CKP: диапазон/производительность",
        possible_causes=["Датчик CKP деградировал", "Плохой контакт/проводка", "Проблемы с зубчатым венцом/синхронизацией"],
        severity="critical",
        recommendations=["Проверить датчик и проводку, исключить механические проблемы синхронизации."],
    ),
    "P0340": DTCInfo(
        code="P0340",
        title="Датчик положения распредвала (CMP): неисправность цепи",
        possible_causes=[
            "Неисправен датчик CMP",
            "Проводка/разъем (обрыв/коррозия/короткое)",
            "Проблемы синхронизации (редко), растяжение цепи/метки",
        ],
        severity="critical",
        recommendations=[
            "Проверить разъем/проводку CMP и стабильность сигнала.",
            "При наличии симптомов (плохой запуск, нестабильная работа) — проверить синхронизацию ГРМ.",
        ],
    ),
    "P0341": DTCInfo(
        code="P0341",
        title="CMP: диапазон/производительность",
        possible_causes=["Датчик CMP деградировал", "Плохой контакт", "Проблемы синхронизации/ГРМ"],
        severity="critical",
        recommendations=["Проверить датчик/проводку, при необходимости — синхронизацию ГРМ."],
    ),
    # Катализатор / эффективность
    "P0420": DTCInfo(
        code="P0420",
        title="Низкая эффективность катализатора (Bank 1)",
        possible_causes=[
            "Катализатор деградировал (часто после длительных пропусков зажигания)",
            "Утечки выхлопа",
            "Неисправный датчик O2 (особенно задний, B1S2)",
        ],
        severity="warn",
        recommendations=[
            "Сначала устраните пропуски/богатую смесь — иначе новый катализатор быстро “умрет”.",
            "Проверьте утечки выхлопа и работу датчиков O2 (до/после катализатора).",
        ],
    ),
}


# --- Утилиты форматирования/вывода ---

def hr(char: str = "-", width: int = 72) -> str:
    return char * width


def now_ts() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def pretty(value) -> str:
    """Безопасно форматируем значения, включая unit-aware типы из python-OBD."""
    try:
        if value is None:
            return "—"
        # python-OBD возвращает Unit.Quantity или уже строку
        return str(value)
    except Exception:
        return repr(value)


# --- Подключение и чтение данных ---

def connect(port: str | None, baud: int | None, fast: bool) -> obd.OBD:
    """
    Подключаемся к ELM327.

    - Если port=None, python-OBD попытается найти порт автоматически.
    - fast=True включает “быструю” инициализацию (не всегда стабильно на некоторых адаптерах).
    """
    kwargs: dict = {}
    if port:
        kwargs["portstr"] = port
    if baud:
        kwargs["baudrate"] = baud
    kwargs["fast"] = fast

    print(hr("="))
    print(f"[{now_ts()}] Подключение к ELM327...")
    if port:
        print(f"- Порт: {port}")
    else:
        print("- Порт: авто-поиск")
    if baud:
        print(f"- Скорость: {baud}")
    print(f"- fast init: {fast}")
    print(hr("="))

    connection = obd.OBD(**kwargs)
    return connection


def read_dtcs(connection: obd.OBD) -> list[tuple[str, str]]:
    """
    Читаем текущие DTC (stored/confirmed).
    Возвращаем список пар (code, description_from_library).
    """
    if not connection.supports(obd.commands.GET_DTC):
        return []

    response = connection.query(obd.commands.GET_DTC)
    if response.is_null():
        return []

    # python-OBD обычно возвращает list[(code, desc)]
    return list(response.value or [])


def read_pending_dtcs(connection: obd.OBD) -> list[tuple[str, str]]:
    """
    Читаем “ожидающие” (pending) DTC, если поддерживается.
    Pending-коды полезны, когда проблема проявляется “иногда”, но MIL еще не загорелся постоянно.
    """
    cmd = getattr(obd.commands, "PENDING_DTC", None)
    if not cmd:
        return []
    if not connection.supports(cmd):
        return []
    response = connection.query(cmd)
    if response.is_null():
        return []
    return list(response.value or [])


def read_sensor(connection: obd.OBD, command: obd.OBDCommand):
    """Читаем один PID/команду безопасно (если поддерживается)."""
    if not connection.supports(command):
        return None
    r = connection.query(command)
    if r.is_null():
        return None
    return r.value


def iter_recommendations(dtcs: Iterable[str]) -> list[str]:
    """Собираем рекомендации по найденным “важным” кодам."""
    recs: list[str] = []
    critical_hit = False

    for code in dtcs:
        info = DTC_KB.get(code)
        if not info:
            continue
        if info.severity == "critical":
            critical_hit = True
        for r in info.recommendations:
            recs.append(f"{code}: {r}")

    if critical_hit:
        recs.append("Общее: при активных пропусках зажигания возможен перегрев/повреждение катализатора.")
        recs.append("Общее: при критичных датчиках CKP/CMP возможны внезапные остановки двигателя — учитывайте безопасность движения.")

    # Уникализируем, сохраняя порядок
    seen: set[str] = set()
    out: list[str] = []
    for r in recs:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def decode_dtc(code: str, lib_desc: str) -> str:
    """
    Формируем расширенную текстовую расшифровку:
    - “официальное” описание из базы python-OBD (если есть)
    - наш KB с причинами/советами для частых кодов
    """
    info = DTC_KB.get(code)
    lines: list[str] = []
    title = info.title if info else (lib_desc or "Неизвестный код")
    sev = f" ({info.severity})" if info else ""

    lines.append(f"{code}: {title}{sev}")
    if lib_desc and (not info or lib_desc.lower() not in title.lower()):
        lines.append(f"  - Описание (из базы): {lib_desc}")

    if info:
        if info.possible_causes:
            lines.append("  - Возможные причины:")
            for c in info.possible_causes:
                lines.append(f"    * {c}")
        if info.recommendations:
            lines.append("  - Рекомендации:")
            for r in info.recommendations:
                lines.append(f"    * {r}")
    else:
        lines.append("  - Подсказка: это может быть общий OBD-II код. Уточните по сервис-мануалу/поиску.")

    return "\n".join(lines)


def print_vehicle_snapshot(connection: obd.OBD) -> None:
    """
    Печатаем “снимок” основных датчиков, которые обычно полезны при проблемах:
    - обороты, скорость, температура ОЖ, нагрузка
    - MAF, MAP (если есть), положение дросселя
    - лямбда/топливные коррекции (если поддерживаются)
    """
    print(hr())
    print("Состояние датчиков (если поддерживается ЭБУ):")

    # Базовые параметры
    rpm = read_sensor(connection, obd.commands.RPM)
    speed = read_sensor(connection, obd.commands.SPEED)
    ect = read_sensor(connection, obd.commands.COOLANT_TEMP)
    load = read_sensor(connection, obd.commands.ENGINE_LOAD)
    throttle = read_sensor(connection, obd.commands.THROTTLE_POS)

    # Воздух/впуск
    maf = read_sensor(connection, obd.commands.MAF)
    map_ = read_sensor(connection, obd.commands.INTAKE_PRESSURE)
    iat = read_sensor(connection, obd.commands.INTAKE_TEMP)

    # Топливные коррекции (часто ключ к “бедно/богато”)
    stft = read_sensor(connection, obd.commands.SHORT_FUEL_TRIM_1)
    ltft = read_sensor(connection, obd.commands.LONG_FUEL_TRIM_1)

    # O2 (может быть не везде доступно одинаково)
    o2_b1s1 = read_sensor(connection, obd.commands.O2_B1S1)
    o2_b1s2 = read_sensor(connection, obd.commands.O2_B1S2)

    rows = [
        ("RPM", rpm),
        ("Speed", speed),
        ("Coolant temp", ect),
        ("Engine load", load),
        ("Throttle pos", throttle),
        ("MAF", maf),
        ("MAP (intake pressure)", map_),
        ("Intake air temp", iat),
        ("STFT B1", stft),
        ("LTFT B1", ltft),
        ("O2 B1S1", o2_b1s1),
        ("O2 B1S2", o2_b1s2),
    ]

    for name, val in rows:
        print(f"- {name:<22}: {pretty(val)}")


def print_connection_info(connection: obd.OBD) -> None:
    """Показываем статусы/протокол/порт для понимания, что мы реально подключились."""
    print(hr())
    print("Подключение:")
    print(f"- Статус: {connection.status()}")
    try:
        print(f"- Порт: {connection.port_name()}")
    except Exception:
        pass
    try:
        print(f"- Протокол: {connection.protocol_name()}")
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Mazda CX-7 OBD-II диагностика через ELM327 (консоль)."
    )
    parser.add_argument(
        "--port",
        default=None,
        help="COM-порт (например COM5). Если не указан — авто-поиск.",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=None,
        help="Скорость порта (например 38400, 9600, 115200). Обычно можно не задавать.",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Быстрая инициализация (иногда нестабильно на дешёвых адаптерах).",
    )
    parser.add_argument(
        "--watch",
        type=float,
        default=0.0,
        help="Если >0 — циклически печатать датчики каждые N секунд (например 1.0).",
    )
    args = parser.parse_args()

    connection = connect(port=args.port, baud=args.baud, fast=args.fast)
    print_connection_info(connection)

    if connection.status() != OBDStatus.CAR_CONNECTED:
        print(hr("!"))
        print("Не удалось подключиться к автомобилю.")
        print("Что проверить:")
        print("- Адаптер ELM327 вставлен в OBD-II разъем и горит/мигает питание.")
        print("- В Windows адаптер виден как COM-порт (Диспетчер устройств → Порты (COM & LPT)).")
        print("- Если Bluetooth: выполнено сопряжение, и создан Serial COM port (SPP).")
        print("- Попробуйте указать порт явно: --port COMx")
        print("- Попробуйте отключить --fast, или сменить baud (--baud 38400 / 9600).")
        return 2

    # 1) Чтение DTC
    dtc_pairs = read_dtcs(connection)
    pending_pairs = read_pending_dtcs(connection)
    dtc_codes = [c for c, _ in dtc_pairs]
    pending_codes = [c for c, _ in pending_pairs]
    recs: list[str] = []

    print(hr())
    if not dtc_pairs and not pending_pairs:
        print("DTC (коды ошибок): не обнаружены (stored/pending по доступным командам).")
    else:
        if dtc_pairs:
            print(f"DTC (stored): найдено {len(dtc_pairs)}")
            print(hr())
            for code, lib_desc in dtc_pairs:
                print(decode_dtc(code, lib_desc))
                print(hr())
        if pending_pairs:
            print(f"DTC (pending): найдено {len(pending_pairs)}")
            print(hr())
            for code, lib_desc in pending_pairs:
                print(decode_dtc(code, lib_desc))
                print(hr())

        recs = iter_recommendations([*dtc_codes, *pending_codes])
        if recs:
            print("Рекомендации по критичным/частым кодам:")
            for r in recs:
                print(f"- {r}")

        # --- Автоматическое логирование DTC и рекомендаций (append, с таймштампом) ---
        all_dtc_text = ""
        for code, lib_desc in (dtc_pairs + pending_pairs):
            all_dtc_text += decode_dtc(code, lib_desc) + "\n" + hr() + "\n"

        log_to_file("DTC Stored/Pending:\n" + all_dtc_text.rstrip())
        if recs:
            log_to_file("Рекомендации по критичным/частым кодам:\n" + "\n".join(recs))

    # 2) Снимок датчиков
    print_vehicle_snapshot(connection)

    # 3) Режим наблюдения (обновление датчиков каждые N секунд)
    if args.watch and args.watch > 0:
        print(hr("="))
        print(f"Режим наблюдения включен: обновление каждые {args.watch:.1f} сек.")
        print("Остановить: Ctrl+C")
        print(hr("="))
        try:
            while True:
                print(f"\n[{now_ts()}] Обновление датчиков")
                print_vehicle_snapshot(connection)
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\nОстановлено пользователем.")

    # Закрываем соединение корректно
    try:
        connection.close()
    except Exception:
        pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())


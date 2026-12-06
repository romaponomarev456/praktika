"""
ШАГ 1. Глубокая разведка logs.zip. Запускать ПОСЛЕ 02_discovery.py.

logs.zip устроен так: logs/{id}/{session_code}.zip - вложенный архив, внутри -
текстовые .log файлы формата:
  [Компонент]  поток  2026-09-20T17:48:56.715704  [Уровень]  сообщение

{id} в пути (1000770, 1002385, ...) совпадает по диапазону с users.id -
похоже, это user_id, но нужно ПРОВЕРИТЬ (см. раздел 1 ниже).

Цели:
  1. Проверить гипотезу: {id} в пути = users.id.
  2. Собрать статистику по уровням логов (I/W/E/D) и топ "тегам"-компонентам.
  3. Поискать упоминания трафика/объёма данных (критично для гипотезы B).
  4. Поискать упоминания ошибок/лимитов/подключения (критично для гипотезы D).
  5. Вытащить примеры строк с ошибками - для дальнейшей классификации.

"""

import zipfile
import io
import re
import os
from collections import Counter, defaultdict

BASE_DIR = "db"
ZIP_PATH = os.path.join(BASE_DIR, "logs.zip")
SAMPLE_N = 60

# Регулярка под формат строки лога: [Tag]  thread  timestamp  [LEVEL]  message
LOG_LINE_RE = re.compile(
    r"^\[(?P<tag>[^\]]+)\]\s+(?P<thread>\S+)\s+(?P<ts>\S+)\s+\[(?P<level>[A-Z])\]\s+(?P<msg>.*)$"
)

# Ключевые слова для поиска (регистронезависимо)
TRAFFIC_KEYWORDS = [
    "traffic", "bytes", "byte", " mb", " gb", "quota", "data usage", "datausage",
    "limit exceeded", "trafficlimit", "data_limit", "usedtraffic", "remaining",
]
ERROR_KEYWORDS = [
    "exception", "error", "crash", "failed", "failure", "timeout", "disconnect",
    "reconnect", "vpn error", "connection lost", "unable to connect",
]
LIMIT_AD_KEYWORDS = [
    "rewardedadlimit", "showad", "limit", "ad shown", "adfailedtoload", "adloaded",
]

def iter_log_files(zip_path, sample_n=None):
    """Генератор: (outer_name, inner_log_name, text_content) по вложенным zip."""
    with zipfile.ZipFile(zip_path) as outer:
        names = [n for n in outer.namelist() if n.endswith(".zip")]
        if sample_n:
            names = names[:sample_n]
        print(f"Обрабатываю {len(names)} вложенных архивов из {len(outer.namelist())} элементов...")
        for outer_name in names:
            try:
                data = outer.read(outer_name)
                with zipfile.ZipFile(io.BytesIO(data)) as inner:
                    for log_name in inner.namelist():
                        if log_name.endswith(".log") or log_name.endswith(".txt"):
                            try:
                                content = inner.read(log_name).decode("utf-8", errors="replace")
                                yield outer_name, log_name, content
                            except Exception as e:
                                print(f"  [пропуск] {outer_name}/{log_name}: {e}")
            except Exception as e:
                print(f"  [пропуск архива] {outer_name}: {e}")

print("=" * 70)
print("1. ПРОВЕРКА: {id} в пути logs/{id}/... - это user_id?")
print("=" * 70)
with zipfile.ZipFile(ZIP_PATH) as z:
    all_names = z.namelist()
    ids_in_path = set()
    for n in all_names:
        parts = n.split("/")
        if len(parts) >= 2 and parts[0] == "logs" and parts[1].isdigit():
            ids_in_path.add(int(parts[1]))
    print(f"Уникальных числовых id в путях: {len(ids_in_path)}")
    print(f"Мин/макс id: {min(ids_in_path) if ids_in_path else '-'} / {max(ids_in_path) if ids_in_path else '-'}")
    print(f"Примеры: {sorted(ids_in_path)[:10]}")
print("""
--> Сравните min/max/примеры с диапазоном users.id из вывода 02_discovery.py.
    Если диапазоны и порядок величины совпадают - весьма вероятно, что это user_id,
    но итоговое подтверждение - по содержимому логов (есть ли там user_id явно)
    либо просто попробовать JOIN на users и посмотреть % совпадений.
""")

print("=" * 70)
print(f"2-5. АНАЛИЗ СОДЕРЖИМОГО ЛОГОВ (выборка: {SAMPLE_N or 'все'} вложенных архивов)")
print("=" * 70)

level_counter = Counter()
tag_counter = Counter()
traffic_hits = []
error_hits = []
limit_ad_hits = []
total_lines = 0
total_files = 0
parse_fail_lines = 0
app_versions = Counter()
os_versions = Counter()

for outer_name, log_name, content in iter_log_files(ZIP_PATH, SAMPLE_N):
    total_files += 1
    lines = content.splitlines()
    for line in lines:
        total_lines += 1
        low = line.lower()

        # версия приложения / ОС из строки запуска
        m = re.search(r"Running on Os\.(\w+); OS version ([\w.]+); App version ([\w.]+)", line)
        if m:
            os_versions[(m.group(1), m.group(2))] += 1
            app_versions[m.group(3)] += 1

        for kw in TRAFFIC_KEYWORDS:
            if kw in low:
                if len(traffic_hits) < 200:
                    traffic_hits.append((outer_name, log_name, line.strip()[:300]))
                break

        for kw in ERROR_KEYWORDS:
            if kw in low:
                if len(error_hits) < 300:
                    error_hits.append((outer_name, log_name, line.strip()[:300]))
                break

        for kw in LIMIT_AD_KEYWORDS:
            if kw in low:
                if len(limit_ad_hits) < 200:
                    limit_ad_hits.append((outer_name, log_name, line.strip()[:300]))
                break

        match = LOG_LINE_RE.match(line)
        if match:
            level_counter[match.group("level")] += 1
            tag_counter[match.group("tag")] += 1
        else:
            parse_fail_lines += 1

print(f"\nОбработано вложенных архивов: {total_files}")
print(f"Всего строк логов: {total_lines:,}")
print(f"Строк, не подошедших под формат [Tag] thread ts [LEVEL] msg: {parse_fail_lines:,} "
      f"({100*parse_fail_lines/max(total_lines,1):.1f}%)")

print("\n--- Распределение по уровням логов ---")
for level, n in level_counter.most_common():
    print(f"  [{level}]: {n:,}")

print("\n--- Топ-30 тегов/компонентов ---")
for tag, n in tag_counter.most_common(30):
    print(f"  {tag}: {n:,}")

print("\n--- Версии приложения (из строк запуска) ---")
for v, n in app_versions.most_common(20):
    print(f"  {v}: {n}")

print("\n--- ОС и версии ОС (из строк запуска) ---")
for (os_, ver), n in os_versions.most_common(20):
    print(f"  {os_} {ver}: {n}")

print(f"\n--- Найдено строк с ключевыми словами ТРАФИК/ОБЪЁМ ДАННЫХ: {len(traffic_hits)} ---")
print("(если пусто - в логах, похоже, нет данных об объёме трафика)")
for outer, log, line in traffic_hits[:40]:
    print(f"  [{outer}/{log}] {line}")

print(f"\n--- Найдено строк с ключевыми словами ОШИБКА/СБОЙ: {len(error_hits)} (показаны первые 60) ---")
for outer, log, line in error_hits[:60]:
    print(f"  [{outer}/{log}] {line}")

print(f"\n--- Найдено строк про РЕКЛАМУ/ЛИМИТ: {len(limit_ad_hits)} (показаны первые 40) ---")
for outer, log, line in limit_ad_hits[:40]:
    print(f"  [{outer}/{log}] {line}")

print("\n\nГОТОВО")


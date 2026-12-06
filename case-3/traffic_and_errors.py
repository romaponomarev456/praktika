"""
ШАГ 2 (логи). Целевое извлечение данных по гипотезам B и D из logs.zip.
Запускать после 04_logs_discovery.py - здесь используем уже найденные паттерны:
  - DisconnectReason.trafficLimitReached / timeLimitReached  -> гипотеза B
  - [TrafficLimitBloc] Traffic info changed: X bytes limit, Y bytes used -> гипотеза B (точные цифры!)
  - уровни [E]/[F] (Error/Fatal) из структурированных логов -> гипотеза D
  - Exception/StackTrace -> гипотеза D (крэши)

В отличие от 04_logs_discovery.py, здесь НЕ гоняем общий regex по каждой строке
(дорого для сотен млн строк) - только точечные быстрые проверки by substring.

Также проверяем гипотезу "{id} в пути = user_id" через join с users.csv.
"""

import duckdb
import zipfile
import io
import re
import os
import csv
from collections import Counter, defaultdict

BASE_DIR = "db"
ZIP_PATH = os.path.join(BASE_DIR, "logs.zip")
OUT_DIR = "db_outputs"
os.makedirs(OUT_DIR, exist_ok=True)

SAMPLE_N = 250

# --- Регулярки для точечного поиска ---
DISCONNECT_RE = re.compile(r"DisconnectReason\.(\w+)")
TRAFFIC_BYTES_RE = re.compile(r"Traffic info changed:\s*(null|\d+)\s*bytes limit,\s*(\d+)\s*bytes used")
LOG_LINE_RE = re.compile(
    r"^\[(?P<tag>[^\]]+)\]\s+(?P<thread>\S+)\s+(?P<ts>\S+)\s+\[(?P<level>[A-Z])\]\s+(?P<msg>.*)$"
)
# нормализация сообщений об ошибках: убираем UUID, числа, request-id, домены - чтобы схожие
# сообщения сгруппировались в один паттерн
NORMALIZE_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"  # uuid
    r"|\b\d+\b"  # любые числа
)

def normalize_msg(msg):
    return NORMALIZE_RE.sub("#", msg)[:150]

def iter_outer_zips(zip_path, sample_n=None):
    with zipfile.ZipFile(zip_path) as outer:
        names = [n for n in outer.namelist() if n.endswith(".zip")]
        if sample_n:
            names = names[:sample_n]
        for outer_name in names:
            # вытаскиваем id пользователя из пути logs/{id}/{file}.zip
            parts = outer_name.split("/")
            folder_id = parts[1] if len(parts) >= 2 and parts[1].isdigit() else None
            try:
                data = outer.read(outer_name)
                with zipfile.ZipFile(io.BytesIO(data)) as inner:
                    for log_name in inner.namelist():
                        if log_name.endswith(".log") or log_name.endswith(".txt"):
                            try:
                                content = inner.read(log_name).decode("utf-8", errors="replace")
                                yield folder_id, outer_name, log_name, content
                            except Exception:
                                pass
            except Exception:
                pass

print(f"Обрабатываю выборку: SAMPLE_N={SAMPLE_N}")

disconnect_reason_counter = Counter()
traffic_samples = []            # (folder_id, bytes_limit, bytes_used, raw_line)
error_msg_counter = Counter()   # (tag, normalized_msg) -> count
fatal_lines = []
exception_lines = []
folder_ids_seen = set()
n_outer_processed = 0

for folder_id, outer_name, log_name, content in iter_outer_zips(ZIP_PATH, SAMPLE_N):
    if folder_id:
        folder_ids_seen.add(folder_id)
    for line in content.splitlines():
        # 1) DisconnectReason
        m = DISCONNECT_RE.search(line)
        if m:
            disconnect_reason_counter[m.group(1)] += 1

        # 2) Traffic bytes (ТОЧНЫЕ ЦИФРЫ)
        m2 = TRAFFIC_BYTES_RE.search(line)
        if m2:
            limit_raw, used_raw = m2.group(1), m2.group(2)
            if limit_raw != "null":  # нас интересуют именно НЕ-null случаи (реальный лимит)
                if len(traffic_samples) < 5000:
                    traffic_samples.append((folder_id, limit_raw, used_raw, line.strip()[:250]))

        # 3) Структурированные [E]/[F] уровни
        if line.startswith("["):
            lm = LOG_LINE_RE.match(line)
            if lm and lm.group("level") in ("E", "F"):
                key = (lm.group("tag"), normalize_msg(lm.group("msg")))
                error_msg_counter[key] += 1
                if lm.group("level") == "F" and len(fatal_lines) < 100:
                    fatal_lines.append((folder_id, outer_name, log_name, line.strip()[:300]))

        # 4) Исключения/краши
        low = line.lower()
        if ("exception" in low or "stacktrace" in low or "fatal exception" in low) and len(exception_lines) < 150:
            exception_lines.append((folder_id, outer_name, log_name, line.strip()[:300]))

    n_outer_processed += 1
    if n_outer_processed % 50 == 0:
        print(f"  ...обработано {n_outer_processed} session-архивов")

print(f"\nВсего обработано session-архивов: {n_outer_processed}")
print(f"Уникальных folder_id (предположительно user_id) в выборке: {len(folder_ids_seen)}")

# --- Проверка: folder_id действительно совпадают с users.id? ---
print("\n" + "=" * 70)
print("ПРОВЕРКА: folder_id из путей logs.zip действительно есть в users.id?")
print("=" * 70)
try:
    con = duckdb.connect()
    users_path = os.path.join(BASE_DIR, "users.csv")
    ids_list = list(folder_ids_seen)
    con.execute("CREATE TABLE folder_ids (id VARCHAR)")
    con.executemany("INSERT INTO folder_ids VALUES (?)", [(i,) for i in ids_list])
    q = f"""
    SELECT count(*) as total_folder_ids,
           count(*) FILTER (WHERE fi.id IN (
               SELECT column0 FROM read_csv('{users_path}', delim=';', header=false, all_varchar=true)
           )) as matched_in_users
    FROM folder_ids fi
    """
    r = con.execute(q).fetchone()
    print(f"Всего folder_id в выборке: {r[0]}")
    print(f"Из них найдено в users.id: {r[1]} ({100*r[1]/r[0]:.1f}%)")
    print("--> Если процент близок к 100% - подтверждено: id в пути logs/{id}/ = users.id")
except Exception as e:
    print(f"Не удалось проверить через users.csv (путь BASE_DIR верный?): {e}")

print("\n" + "=" * 70)
print("B. РАСПРЕДЕЛЕНИЕ ПРИЧИН ОТКЛЮЧЕНИЯ (DisconnectReason)")
print("=" * 70)
total_disc = sum(disconnect_reason_counter.values())
for reason, n in disconnect_reason_counter.most_common():
    print(f"  {reason}: {n:,} ({100*n/total_disc:.1f}%)" if total_disc else f"  {reason}: {n:,}")

print("\n" + "=" * 70)
print(f"B. ТОЧНЫЕ ЗНАЧЕНИЯ bytes limit / bytes used (не-null случаи): {len(traffic_samples)} найдено")
print("=" * 70)
if traffic_samples:
    with open(os.path.join(OUT_DIR, "B_traffic_bytes_samples.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["folder_id", "bytes_limit", "bytes_used", "raw_line"])
        w.writerows(traffic_samples)
    print(f"[сохранено -> B_traffic_bytes_samples.csv, {len(traffic_samples)} строк]")
    print("Примеры (первые 20):")
    for fid, lim, used, line in traffic_samples[:20]:
        print(f"  folder_id={fid}  limit={lim} bytes  used={used} bytes  |  {line}")
else:
    print("НЕ НАЙДЕНО ни одного случая с не-null bytes limit в этой выборке.")
    print("Возможно, нужно увеличить SAMPLE_N (в выборку могли не попасть бесплатные пользователи),")
    print("либо бесплатным пользователям лимит тоже приходит как null (сервер его не передаёт),")
    print("и тогда гипотеза B окончательно 'недостаточно данных' даже с учётом логов.")

print("\n" + "=" * 70)
print(f"D. ТОП НОРМАЛИЗОВАННЫХ СООБЩЕНИЙ УРОВНЯ [E]/[F] (всего уникальных: {len(error_msg_counter)})")
print("=" * 70)
with open(os.path.join(OUT_DIR, "D_error_messages.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["tag", "normalized_message", "count"])
    for (tag, msg), n in error_msg_counter.most_common():
        w.writerow([tag, msg, n])
print("[сохранено -> D_error_messages.csv]")
print("Топ-50:")
for (tag, msg), n in error_msg_counter.most_common(50):
    print(f"  [{tag}] {msg}  -- {n:,}")

print("\n" + "=" * 70)
print(f"D. FATAL-строки (уровень [F]): {len(fatal_lines)} примеров")
print("=" * 70)
for fid, outer, log, line in fatal_lines[:30]:
    print(f"  [user~{fid} | {outer}/{log}] {line}")

print("\n" + "=" * 70)
print(f"D. Строки с Exception/StackTrace: {len(exception_lines)} примеров")
print("=" * 70)
for fid, outer, log, line in exception_lines[:40]:
    print(f"  [user~{fid} | {outer}/{log}] {line}")

print("\n\nГОТОВО")

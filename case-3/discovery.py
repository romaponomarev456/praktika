

import duckdb
import zipfile
import os

BASE_DIR = "db" 

con = duckdb.connect()

def count_rows(path_glob, label):
    try:
        n = con.execute(f"SELECT count(*) FROM read_csv('{path_glob}', delim=';', header=false, quote='\"', escape='\"', all_varchar=true)").fetchone()[0]
        print(f"{label}: {n:,} строк")
    except Exception as e:
        print(f"{label}: ОШИБКА чтения -> {e}")

print("=" * 60)
print("1. РАЗМЕРЫ ТАБЛИЦ")
print("=" * 60)

tables = {
    "users.csv": "users",
    "devices.csv": "devices",
    "device_code.csv": "device_code",
    "advertising_ids.csv": "advertising_ids",
    "external_accounts.csv": "external_accounts",
    "sessions.csv": "sessions",
    "subscribe.csv": "subscribe",
    "orders.csv": "orders",
    "transactions.csv": "transactions",
    "saved_payment_methods.csv": "saved_payment_methods",
    "user_blocks.csv": "user_blocks",
    "adv_view_history.csv": "adv_view_history",
    "proxy_user_connection_logs.csv": "proxy_user_connection_logs",
    "referral_history.csv": "referral_history",
    "referral_code_used.csv": "referral_code_used",
}
for fname, label in tables.items():
    count_rows(os.path.join(BASE_DIR, fname), label)

# Помесячные логи подключений - читаем всё через glob
conn_glob = os.path.join(BASE_DIR, "user_connection_logs_*.csv")
count_rows(conn_glob, "user_connection_logs (все месяцы)")

print()
print("=" * 60)
print("2. ДИАПАЗОНЫ ДАТ (created_at) - проверка таймзон/качества")
print("=" * 60)

date_checks = [
    ("users.csv", "users", 5),      # created_at - 6-я колонка (индекс 5, 0-based)
    ("sessions.csv", "sessions", 3),
    ("orders.csv", "orders", 5),
    ("subscribe.csv", "subscribe", 3),
]
for fname, label, col_idx in date_checks:
    path = os.path.join(BASE_DIR, fname)
    try:
        q = f"""
        SELECT min(column{col_idx:02d}) as min_dt, max(column{col_idx:02d}) as max_dt, count(*) as n
        FROM read_csv('{path}', delim=';', header=false, quote='"', escape='"', all_varchar=true)
        """
        r = con.execute(q).fetchone()
        print(f"{label}.created_at: min={r[0]}  max={r[1]}  n={r[2]:,}")
    except Exception as e:
        print(f"{label}: ОШИБКА -> {e}")

print()
print("=" * 60)
print("3. DISTINCT СТАТУСЫ (критично для WHERE в основном анализе)")
print("=" * 60)

distinct_checks = [
    ("orders.csv", "orders", 4, "status"),       # column04 = status (0-based index 4)
    ("transactions.csv", "transactions", 4, "status"),
    ("user_blocks.csv", "user_blocks", 5, "type"),
    ("devices.csv", "devices", 4, "client_type"),
    ("devices.csv", "devices", 5, "os"),
]
for fname, label, col_idx, colname in distinct_checks:
    path = os.path.join(BASE_DIR, fname)
    try:
        q = f"""
        SELECT column{col_idx:02d} as val, count(*) as n
        FROM read_csv('{path}', delim=';', header=false, quote='"', escape='"', all_varchar=true)
        GROUP BY 1 ORDER BY n DESC LIMIT 20
        """
        rows = con.execute(q).fetchall()
        print(f"\n{label}.{colname} (топ-20 значений):")
        for v, n in rows:
            print(f"    {v!r}: {n:,}")
    except Exception as e:
        print(f"{label}.{colname}: ОШИБКА -> {e}")

print()
print("=" * 60)
print("4. ЗАПОЛНЕННОСТЬ ПОЛЕЙ ДЛЯ АНТИФРОД-ДЕТЕКЦИИ (devices)")
print("=" * 60)
path = os.path.join(BASE_DIR, "devices.csv")
try:
    q = f"""
    SELECT
        count(*) as total,
        count(*) FILTER (WHERE column02 IS NOT NULL AND column02 != '') as has_device_identifier,
        count(*) FILTER (WHERE column04 IS NOT NULL AND column04 != '') as has_client_type,
        count(*) FILTER (WHERE column05 IS NOT NULL AND column05 != '') as has_os,
        count(*) FILTER (WHERE column08 IS NOT NULL AND column08 != '') as has_brand
    FROM read_csv('{path}', delim=';', header=false, quote='"', escape='"', all_varchar=true)
    """
    r = con.execute(q).fetchone()
    total = r[0]
    print(f"Всего devices: {total:,}")
    print(f"  device_identifier заполнен: {r[1]:,} ({100*r[1]/total:.1f}%)")
    print(f"  client_type заполнен:       {r[2]:,} ({100*r[2]/total:.1f}%)")
    print(f"  os заполнен:                {r[3]:,} ({100*r[3]/total:.1f}%)")
    print(f"  brand заполнен:             {r[4]:,} ({100*r[4]/total:.1f}%)")
except Exception as e:
    print("ОШИБКА:", e)

print()
print("=" * 60)
print("5. СОДЕРЖИМОЕ logs.zip - САМОЕ ВАЖНОЕ")
print("=" * 60)
zip_path = os.path.join(BASE_DIR, "logs.zip")
try:
    with zipfile.ZipFile(zip_path) as z:
        infos = z.infolist()
        print(f"Всего файлов внутри: {len(infos)}")
        print("Первые 30 файлов (имя, размер в байтах):")
        for info in infos[:30]:
            print(f"    {info.filename}  -  {info.file_size:,} bytes")
        # Пробуем прочитать небольшой кусок первого файла, чтобы понять формат
        first_file = infos[0]
        print(f"\nПревью первых ~3000 байт файла '{first_file.filename}':")
        with z.open(first_file.filename) as f:
            chunk = f.read(3000)
            try:
                print(chunk.decode("utf-8", errors="replace"))
            except Exception:
                print(chunk)
except Exception as e:
     

print()
print("ГОТОВО")

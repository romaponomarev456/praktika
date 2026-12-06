

import pandas as pd
import re
import os

OUT_DIR = "db_outputs"
path = os.path.join(OUT_DIR, "B_traffic_bytes_samples.csv")

df = pd.read_csv(path)
df["bytes_limit"] = pd.to_numeric(df["bytes_limit"], errors="coerce")
df["bytes_used"] = pd.to_numeric(df["bytes_used"], errors="coerce")

# достаём таймстамп из raw_line, если есть (формат ...T17.48.56... или YYYY-MM-DDTHH:MM:SS)
def extract_ts(line):
    m = re.search(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", str(line))
    return m.group(1) if m else None

df["ts"] = df["raw_line"].apply(extract_ts)
df = df.sort_values(["folder_id", "ts"])

print(f"Всего строк: {len(df)}")
print(f"Уникальных пользователей (folder_id) с не-null лимитом: {df['folder_id'].nunique()}")

print("\n--- Распределение GB-лимита (по уникальным наблюдаемым значениям на пользователя) ---")
per_user_limits = df.groupby("folder_id")["bytes_limit"].unique()
all_limit_values_gb = []
n_distinct_limits_per_user = []
bump_sizes_mb = []
for uid, vals in per_user_limits.items():
    vals_sorted = sorted(vals)
    n_distinct_limits_per_user.append(len(vals_sorted))
    for v in vals_sorted:
        all_limit_values_gb.append(v / (1024**3))
    for i in range(1, len(vals_sorted)):
        delta_mb = (vals_sorted[i] - vals_sorted[i-1]) / (1024**2)
        if delta_mb > 0:
            bump_sizes_mb.append(delta_mb)

limits_s = pd.Series(all_limit_values_gb)
print(limits_s.describe(percentiles=[0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99]))

print("\n--- Сколько раз лимит менялся (увеличивался) за пользователя ---")
print(pd.Series(n_distinct_limits_per_user).describe())

print(f"\n--- Размеры 'прибавок' к лимиту (вероятно, награда за просмотр рекламы), МБ: {len(bump_sizes_mb)} случаев ---")
if bump_sizes_mb:
    print(pd.Series(bump_sizes_mb).describe(percentiles=[0.1, 0.5, 0.9]))
    print("Топ-10 уникальных размеров прибавки (МБ, округлено):")
    print(pd.Series([round(b) for b in bump_sizes_mb]).value_counts().head(10))

print("\n--- Максимальная доля использованного лимита (used/limit) на пользователя ---")
df["ratio"] = df["bytes_used"] / df["bytes_limit"]
max_ratio_per_user = df.groupby("folder_id")["ratio"].max()
print(max_ratio_per_user.describe(percentiles=[0.1, 0.5, 0.9, 0.95, 0.99]))
print(f"\nДоля пользователей (в этой выборке), у кого ratio >= 0.95 (почти/полностью исчерпали лимит): "
      f"{(max_ratio_per_user >= 0.95).mean()*100:.1f}%")

print("\nГОТОВО")


import duckdb
import os

BASE_DIR = "db"
OUT_DIR = "db_outputs"
os.makedirs(OUT_DIR, exist_ok=True)

con = duckdb.connect()

def p(path):
    return os.path.join(BASE_DIR, path)

def csv(path, cols):
    """cols: list of (name, type) -> builds read_csv with explicit names, all read as given type."""
    names = ", ".join(f"'{n}': '{t}'" for n, t in cols)
    return f"read_csv('{p(path)}', delim=';', header=false, quote='\"', escape='\"', columns={{{names}}}, ignore_errors=true)"

# ---------------------------------------------------------------------------
# Регистрация таблиц (VARCHAR почти везде - приводим типы в запросах через TRY_CAST,
# т.к. в данных встречаются "битые" значения вроде '0001-01-01 02:30:17+02:30:17')
# ---------------------------------------------------------------------------

USERS = csv("users.csv", [
    ("id","VARCHAR"),("name","VARCHAR"),("email","VARCHAR"),("password","VARCHAR"),
    ("is_verified","VARCHAR"),("created_at","VARCHAR"),("updated_at","VARCHAR"),
    ("deleted_at","VARCHAR"),("logout_at","VARCHAR"),("trial_used_at","VARCHAR"),
    ("remna_id","VARCHAR"),("remna_short_id","VARCHAR"),("referrer_user_id","VARCHAR"),
    ("referal_balance","VARCHAR"),("role","VARCHAR"),("referral_config_id","VARCHAR"),
    ("dashamail_id","VARCHAR"),("segment_id","VARCHAR"),("ga4_client_id","VARCHAR"),
    ("is_was_guest","VARCHAR"),("beta_tester","VARCHAR"),("appmetrica_device_id","VARCHAR"),
    ("appmetrica_profile_id","VARCHAR"),
])

DEVICES = csv("devices.csv", [
    ("id","VARCHAR"),("user_id","VARCHAR"),("device_identifier","VARCHAR"),
    ("device_name","VARCHAR"),("client_type","VARCHAR"),("os","VARCHAR"),
    ("last_seen","VARCHAR"),("in_sub","VARCHAR"),("brand","VARCHAR"),
    ("fcm_push_token","VARCHAR"),("hms_push_token","VARCHAR"),("push_tokens_updated_at","VARCHAR"),
])

SESSIONS = csv("sessions.csv", [
    ("id","VARCHAR"),("user_id","VARCHAR"),("device_id","VARCHAR"),("created_at","VARCHAR"),
    ("last_accessed_at","VARCHAR"),("revoked_at","VARCHAR"),("ip_address","VARCHAR"),
    ("user_agent","VARCHAR"),("expired_at","VARCHAR"),
])

ORDERS = csv("orders.csv", [
    ("id","VARCHAR"),("user_id","VARCHAR"),("product_id","VARCHAR"),("amount","VARCHAR"),
    ("status","VARCHAR"),("created_at","VARCHAR"),("updated_at","VARCHAR"),
    ("pre_payment","VARCHAR"),("trial","VARCHAR"),("period_id","VARCHAR"),("provider_id","VARCHAR"),
])

SUBSCRIBE = csv("subscribe.csv", [
    ("id","VARCHAR"),("user_id","VARCHAR"),("product_id","VARCHAR"),("expired_time","VARCHAR"),
    ("created_at","VARCHAR"),("order_id","VARCHAR"),("disabled_at","VARCHAR"),
    ("next_product_id","VARCHAR"),("pre_payment","VARCHAR"),("pre_payment_notification","VARCHAR"),
    ("next_period_id","VARCHAR"),
])

TRANSACTIONS = csv("transactions.csv", [
    ("id","VARCHAR"),("order_id","VARCHAR"),("amount","VARCHAR"),("payment_link","VARCHAR"),
    ("status","VARCHAR"),("raw_response_payment","VARCHAR"),("created_at","VARCHAR"),("updated_at","VARCHAR"),
])

PRODUCT = csv("product.csv", [
    ("id","VARCHAR"),("name","VARCHAR"),("gradient_color","VARCHAR"),("limit_id","VARCHAR"),
    ("image_url","VARCHAR"),("tap_url","VARCHAR"),("created_at","VARCHAR"),
    ("amount","VARCHAR"),("currency","VARCHAR"),
])

PRODUCT_TRIAL = csv("product_trial.csv", [
    ("id","VARCHAR"),("product_id","VARCHAR"),("amount","VARCHAR"),("currency","VARCHAR"),
    ("duration","VARCHAR"),("enabled","VARCHAR"),("duration_days","VARCHAR"),
])

USER_BLOCKS = csv("user_blocks.csv", [
    ("id","VARCHAR"),("user_id","VARCHAR"),("block_start","VARCHAR"),("block_end","VARCHAR"),
    ("block_reason","VARCHAR"),("type","VARCHAR"),
])

ADV_VIEW = csv("adv_view_history.csv", [("id","VARCHAR"),("user_id","VARCHAR"),("created_at","VARCHAR")])

CONN_LOGS = csv("user_connection_logs_*.csv", [
    ("id","VARCHAR"),("user_id","VARCHAR"),("node_id","VARCHAR"),
    ("subscribe_id","VARCHAR"),("created_at","VARCHAR"),
])

EXTERNAL_ACC = csv("external_accounts.csv", [
    ("id","VARCHAR"),("account_id","VARCHAR"),("service_name","VARCHAR"),
    ("user_id","VARCHAR"),("created_at","VARCHAR"),("raw_info","VARCHAR"),
])

for name, view in [
    ("users", USERS), ("devices", DEVICES), ("sessions", SESSIONS), ("orders", ORDERS),
    ("subscribe", SUBSCRIBE), ("transactions", TRANSACTIONS), ("product", PRODUCT),
    ("product_trial", PRODUCT_TRIAL), ("user_blocks", USER_BLOCKS),
    ("adv_view_history", ADV_VIEW), ("conn_logs", CONN_LOGS), ("external_accounts", EXTERNAL_ACC),
]:
    con.execute(f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM {view}")

def run(title, sql, save_as=None):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)
    try:
        df = con.execute(sql).df()
        print(df.to_string(index=False))
        if save_as:
            df.to_csv(os.path.join(OUT_DIR, save_as), index=False)
            print(f"[сохранено -> {save_as}]")
    except Exception as e:
        print(f"ОШИБКА: {e}")

# ===========================================================================
# A. МУЛЬТИАККАУНТИНГ РАДИ ТРИАЛА
# ===========================================================================

run("A1. Сколько уникальных сочетаний (ip_address) связано с >1 user_id в sessions "
    "(признак общего устройства/NAT на нескольких аккаунтах)",
    """
    WITH ip_users AS (
        SELECT ip_address, COUNT(DISTINCT user_id) AS n_users, COUNT(*) AS n_sessions
        FROM sessions
        WHERE ip_address IS NOT NULL AND ip_address != ''
        GROUP BY ip_address
    )
    SELECT
        COUNT(*) FILTER (WHERE n_users = 1) AS ip_with_1_user,
        COUNT(*) FILTER (WHERE n_users BETWEEN 2 AND 3) AS ip_with_2_3_users,
        COUNT(*) FILTER (WHERE n_users > 3) AS ip_with_4plus_users,
        MAX(n_users) AS max_users_per_ip
    FROM ip_users
    """, "A1_ip_multiuser.csv")

run("A2. Распределение числа аккаунтов на один device_identifier (непустой)",
    """
    WITH per_device AS (
        SELECT device_identifier, COUNT(DISTINCT user_id) AS n_users
        FROM devices
        WHERE device_identifier IS NOT NULL AND device_identifier != ''
        GROUP BY device_identifier
    )
    SELECT n_users, COUNT(*) AS n_devices
    FROM per_device
    GROUP BY n_users ORDER BY n_users
    """, "A2_device_multiuser.csv")

run("A2b. ТОП device_identifier по числу разных user_id (нужно для исключения "
    "'мусорных'/дефолтных значений из антифрод-анализа)",
    """
    SELECT device_identifier, COUNT(DISTINCT user_id) AS n_users
    FROM devices
    WHERE device_identifier IS NOT NULL AND device_identifier != ''
    GROUP BY device_identifier
    ORDER BY n_users DESC
    LIMIT 30
    """, "A2b_top_device_identifiers.csv")

run("A3. Триалы без последующей оплаты + повторная регистрация с того же IP "
    "(нужна проверка орфографии статусов orders.status из discovery-шага!)",
    """
    WITH trial_orders AS (
        SELECT o.user_id, o.created_at AS trial_at
        FROM orders o
        WHERE o.trial = 't'
    ),
    paid_after AS (
        SELECT t.user_id, MIN(TRY_CAST(o2.created_at AS TIMESTAMP)) AS first_paid_at
        FROM trial_orders t
        JOIN orders o2 ON o2.user_id = t.user_id AND o2.trial = 'f'
            AND o2.status = 'paid'
        GROUP BY t.user_id
    )
    SELECT
        COUNT(DISTINCT t.user_id) AS total_trial_users,
        COUNT(DISTINCT p.user_id) AS converted_to_paid,
        COUNT(DISTINCT t.user_id) - COUNT(DISTINCT p.user_id) AS trial_no_paid
    FROM trial_orders t
    LEFT JOIN paid_after p ON p.user_id = t.user_id
    """, "A3_trial_conversion.csv")

run("A4. Среднее время между регистрациями аккаунтов с одного IP (если >1 аккаунта на IP)",
    """
    WITH ip_regs AS (
        SELECT s.ip_address, u.id AS user_id, MIN(TRY_CAST(u.created_at AS TIMESTAMP)) AS reg_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.ip_address IS NOT NULL AND s.ip_address != ''
        GROUP BY s.ip_address, u.id
    ),
    ranked AS (
        SELECT ip_address, reg_at,
               LAG(reg_at) OVER (PARTITION BY ip_address ORDER BY reg_at) AS prev_reg_at
        FROM ip_regs
    )
    SELECT
        COUNT(*) AS n_pairs,
        AVG(EXTRACT(EPOCH FROM (reg_at - prev_reg_at))/3600.0) AS avg_hours_between_regs,
        MEDIAN(EXTRACT(EPOCH FROM (reg_at - prev_reg_at))/3600.0) AS median_hours_between_regs
    FROM ranked
    WHERE prev_reg_at IS NOT NULL
    """, "A4_time_between_regs.csv")

# ===========================================================================
# B. ЛИМИТЫ БЕСПЛАТНОГО ТАРИФА
# ===========================================================================
print("\n" + "=" * 70)
print("B. ЛИМИТЫ ТРАФИКА — НЕ МОЖЕТ БЫТЬ ПОСЧИТАНО")
print("=" * 70)
print("""
В предоставленных таблицах НЕТ поля объёма трафика (байт/МБ). Таблицы
user_connection_logs/proxy_user_connection_logs фиксируют только факт
подключения (user_id, node_id, subscribe_id, created_at), без объёма данных.
Таблица sub_limit (где должны быть сами значения лимитов) в дампе отсутствует.

Если объём трафика логируется где-то в logs.zip - результаты 02_discovery.py
(раздел 5) покажут формат, и сюда можно будет добавить соответствующий запрос.
До тех пор гипотеза B помечается "недостаточно данных".

Частично заменяющая метрика - косвенный признак упора в лимит: ЧАСТОТА
новых подключений (node_id меняется) в течение дня может коррелировать с
перелимитом (пользователь переподключается после того, как ему порезали
скорость/показали рекламу). Ниже - такая прокси-метрика (слабая, косвенная).
""")

run("B-proxy. Частота переподключений в день для пользователей БЕЗ платной подписки "
    "(ИСПРАВЛЕНО: у Basic/free нет строк в subscribe, поэтому free = нет записи в subscribe вообще)",
    """
    WITH free_users AS (
        SELECT id AS user_id FROM users
        WHERE id NOT IN (SELECT DISTINCT user_id FROM subscribe WHERE user_id IS NOT NULL)
    ),
    daily_conns AS (
        SELECT cl.user_id, DATE_TRUNC('day', TRY_CAST(cl.created_at AS TIMESTAMP)) AS day,
               COUNT(*) AS n_connections
        FROM conn_logs cl
        JOIN free_users fu ON fu.user_id = cl.user_id
        GROUP BY 1, 2
    )
    SELECT
        approx_quantile(n_connections, 0.5) AS p50,
        approx_quantile(n_connections, 0.75) AS p75,
        approx_quantile(n_connections, 0.90) AS p90,
        approx_quantile(n_connections, 0.95) AS p95,
        approx_quantile(n_connections, 0.99) AS p99,
        MAX(n_connections) AS max_val,
        COUNT(*) AS n_user_days
    FROM daily_conns
    """, "B_proxy_daily_reconnects.csv")

run("B-ads. Сколько раз в среднем пользователи без платной подписки смотрят рекламу "
    "(adv_view_history) в день",
    """
    WITH free_users AS (
        SELECT id AS user_id FROM users
        WHERE id NOT IN (SELECT DISTINCT user_id FROM subscribe WHERE user_id IS NOT NULL)
    ),
    daily_ads AS (
        SELECT a.user_id, DATE_TRUNC('day', TRY_CAST(a.created_at AS TIMESTAMP)) AS day,
               COUNT(*) AS n_ads
        FROM adv_view_history a
        JOIN free_users fu ON fu.user_id = a.user_id
        GROUP BY 1, 2
    )
    SELECT approx_quantile(n_ads,0.5) AS p50, approx_quantile(n_ads,0.9) AS p90,
           AVG(n_ads) AS avg_ads_per_day, COUNT(*) AS n_user_days
    FROM daily_ads
    """, "B_ads_per_day.csv")

# ===========================================================================
# C. ПУТЬ ДО ПЛАТНОЙ ПОДПИСКИ
# ===========================================================================

run("C1. Когорты: купившие после триала / без триала / не купившие (доли)",
    """
    WITH reg AS (
        SELECT id AS user_id, TRY_CAST(created_at AS TIMESTAMP) AS reg_at FROM users
    ),
    had_trial AS (
        SELECT DISTINCT user_id FROM orders WHERE trial = 't'
    ),
    first_paid AS (
        SELECT user_id, MIN(TRY_CAST(created_at AS TIMESTAMP)) AS first_paid_at
        FROM orders
        WHERE trial = 'f' AND status = 'paid'
        GROUP BY user_id
    )
    SELECT
        COUNT(*) AS total_users,
        COUNT(*) FILTER (WHERE ht.user_id IS NOT NULL AND fp.user_id IS NOT NULL) AS bought_after_trial,
        COUNT(*) FILTER (WHERE ht.user_id IS NULL AND fp.user_id IS NOT NULL) AS bought_without_trial,
        COUNT(*) FILTER (WHERE fp.user_id IS NULL) AS never_bought
    FROM reg r
    LEFT JOIN had_trial ht ON ht.user_id = r.user_id
    LEFT JOIN first_paid fp ON fp.user_id = r.user_id
    """, "C1_cohorts.csv")

run("C2. Медиана/распределение дней от регистрации до первой оплаты",
    """
    WITH reg AS (SELECT id AS user_id, TRY_CAST(created_at AS TIMESTAMP) AS reg_at FROM users),
    first_paid AS (
        SELECT user_id, MIN(TRY_CAST(created_at AS TIMESTAMP)) AS first_paid_at
        FROM orders WHERE trial = 'f' AND status = 'paid'
        GROUP BY user_id
    ),
    diffs AS (
        SELECT EXTRACT(EPOCH FROM (fp.first_paid_at - r.reg_at))/86400.0 AS days_to_pay
        FROM reg r JOIN first_paid fp ON fp.user_id = r.user_id
        WHERE fp.first_paid_at >= r.reg_at
    )
    SELECT
        approx_quantile(days_to_pay,0.5) AS median_days,
        approx_quantile(days_to_pay,0.25) AS p25,
        approx_quantile(days_to_pay,0.75) AS p75,
        approx_quantile(days_to_pay,0.90) AS p90,
        COUNT(*) FILTER (WHERE days_to_pay < 1) AS paid_same_day,
        COUNT(*) AS n
    FROM diffs
    """, "C2_days_to_pay.csv")

run("C3. Конверсия в оплату по платформе (devices.os)",
    """
    WITH first_paid AS (
        SELECT user_id, MIN(TRY_CAST(created_at AS TIMESTAMP)) AS first_paid_at
        FROM orders WHERE trial = 'f' AND status = 'paid'
        GROUP BY user_id
    ),
    user_os AS (
        -- берём самое частое os на пользователя (может быть несколько устройств)
        SELECT user_id, os, COUNT(*) AS n
        FROM devices WHERE os IS NOT NULL AND os != ''
        GROUP BY user_id, os
        QUALIFY ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY n DESC) = 1
    )
    SELECT uo.os,
           COUNT(DISTINCT u.id) AS total_users,
           COUNT(DISTINCT fp.user_id) AS paid_users,
           100.0*COUNT(DISTINCT fp.user_id)/COUNT(DISTINCT u.id) AS conv_pct
    FROM users u
    LEFT JOIN user_os uo ON uo.user_id = u.id
    LEFT JOIN first_paid fp ON fp.user_id = u.id
    GROUP BY uo.os
    ORDER BY total_users DESC
    """, "C3_conversion_by_platform.csv")

# ===========================================================================
# E. ДОПОЛНИТЕЛЬНО: отток/удержание, сезонность, платформы
# ===========================================================================

run("E1. Отток по тарифам: доля подписок, у которых disabled_at заполнен",
    """
    SELECT s.product_id, pr.name,
           COUNT(*) AS total_subs,
           COUNT(*) FILTER (WHERE s.disabled_at IS NOT NULL AND s.disabled_at != '') AS disabled_subs,
           100.0*COUNT(*) FILTER (WHERE s.disabled_at IS NOT NULL AND s.disabled_at != '')/COUNT(*) AS churn_pct
    FROM subscribe s
    LEFT JOIN product pr ON pr.id = s.product_id
    GROUP BY s.product_id, pr.name
    ORDER BY total_subs DESC
    """, "E1_churn_by_product.csv")

run("E2. Распределение пользователей и устройств по OS (вся база)",
    """
    SELECT os, COUNT(DISTINCT user_id) AS n_users, COUNT(*) AS n_devices
    FROM devices
    WHERE os IS NOT NULL AND os != ''
    GROUP BY os ORDER BY n_users DESC
    """, "E2_users_by_os.csv")

run("E3. Регистрации по месяцам (сезонность)",
    """
    SELECT DATE_TRUNC('month', TRY_CAST(created_at AS TIMESTAMP)) AS month,
           COUNT(*) AS n_registrations
    FROM users
    GROUP BY 1 ORDER BY 1
    """, "E3_registrations_by_month.csv")

run("E4. Блокировки аккаунтов (user_blocks) по месяцам и типу — сигнал антифрода",
    """
    SELECT DATE_TRUNC('month', TRY_CAST(block_start AS TIMESTAMP)) AS month,
           type, COUNT(*) AS n_blocks, COUNT(DISTINCT user_id) AS n_users
    FROM user_blocks
    GROUP BY 1,2 ORDER BY 1,2
    """, "E4_blocks_by_month.csv")

print("\n\nВСЕ РЕЗУЛЬТАТЫ СОХРАНЕНЫ В", OUT_DIR)


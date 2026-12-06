# Карта данных — Pipster VPN

Источник: дамп PostgreSQL (34 таблицы, CSV без заголовков, схема колонок — в `db_structure/`) +
клиентские логи приложения (`logs.zip`). Сервис — VPN с подпиской, клиенты — Android, iOS,
Windows, macOS (`client_app_config`).

## 1. Пользователи / аккаунты / устройства

| Таблица | Назначение | Ключи / связи |
|---|---|---|
| `users` | аккаунты (1.84М) | PK `id`; FK `referrer_user_id→users.id` |
| `devices` | устройства пользователя (2.38М) | PK `id`; FK `user_id→users.id`. `device_identifier` — билд-номер ОС/модель устройства (например, `AP3A.240905.015.A2`), общий для многих реальных устройств — не уникальный ID инсталляции |
| `device_code` | коды привязки устройства | FK `device_id→devices.id` |
| `advertising_ids` | рекламные ID (IDFA/GAID) | без FK на users — связь только через внешнюю аналитику |
| `external_accounts` | вход через соцсети (OAuth) | FK `user_id→users.id` |
| `sessions` | сессии входа (3.05М) | FK `user_id`, `device_id`; поля `ip_address`, `user_agent` |
| `user_blocks` | блокировки аккаунта | FK `user_id`; `block_reason`, `type` (BAN_TEMP/BAN_FOREVER) |

Уникальный пользователь = `users.id`. Для антифрод-анализа IP (`sessions.ip_address`) —
единственный практически пригодный признак общности устройств; `device_identifier` не
используется по причине выше.

## 2. Подписки / тарифы / платежи / триалы

| Таблица | Назначение |
|---|---|
| `product` | тарифы: Basic (free, $0), Silver ($8.99), Gold ($12.49), Diamond ($21.99), Lite ($4.49) |
| `product_periods`, `product_period_discounts` | периоды подписки (1/6/12/24 мес) и скидки |
| `product_trial` | триал: product_id=5 (Lite), $1, 3 дня |
| `country_disabled_products` | Basic отключён в KZ, RU, US |
| `orders` | заказы; `status`: paid / failed / pending; `trial` (bool) |
| `transactions` | платёжные транзакции, FK `order_id` |
| `subscribe` | активные/исторические подписки. **У Basic (free) нет строк в этой таблице** — бесплатный пользователь определяется как `users.id NOT IN (SELECT user_id FROM subscribe)` |
| `saved_payment_methods`, `payment_providers`, `payment_categories`, `currency_rates` | платёжные справочники |
| `referral_config`, `referral_code_used`, `referral_history` | реферальная программа (10%) |

## 3. Потребление трафика

Таблицы подключений (`user_connection_logs` — 22.75М строк помесячно, `proxy_user_connection_logs`
— 341К) фиксируют только факт подключения: `user_id, node_id, subscribe_id, created_at` — без
объёма переданных данных. Фактические значения трафик-лимита и объёма использования получены из
клиентских логов приложения (`logs.zip`): событие `[TrafficLimitBloc] Traffic info changed: X
bytes limit, Y bytes used`, а также событие отключения `DisconnectReason.trafficLimitReached` /
`DisconnectReason.timeLimitReached` (лимит по времени подключения срабатывает чаще лимита по
трафику).

## 4. События клиента / реклама

| Таблица | Назначение |
|---|---|
| `adv_view_history` | факт показа рекламы пользователю (7.55М) |
| `mobile_version` | версии приложения по платформам, feature-флаги (реклама, рефералка) |
| `locations`, `nodes`, `server_categories` | серверная инфраструктура VPN |
| `save_location` | сохранённые локации пользователя |

## 5. Логи инцидентов / ошибок

`logs.zip` — архив из 926 вложенных session-архивов `logs/{user_id}/{session}.zip`, каждый
содержит текстовые логи приложения (Flutter) формата
`[Компонент] поток время [Уровень] сообщение` и отдельные файлы VPN-движка
(`vpn_access_log.txt`, `vpn_error_log.txt`). Число в пути — `users.id` (подтверждено по
диапазону значений: от 291 до 1 857 326 при общем числе пользователей 1.84М).

Основной источник сведений о клиентских ошибках — именно эти логи; таблица `task_history` в
дампе относится к серверным операциям (создание/обновление VPN-нод), а не к ошибкам клиента.

## Допущения и ограничения

1. Уникальный пользователь — `users.id`; активность — наличие записи в `sessions` или
   `user_connection_logs` за период.
2. Отсутствуют таблицы `sub_limit`, `proxy_nodes`, `dashamail_lists` — не критично, т.к. данные
   о лимитах трафика получены из клиентских логов.
3. `device_identifier` не используется в антифрод-анализе (см. п.1 карты).
4. CSV без заголовков — порядок колонок соответствует `db_structure/`.
5. Время — `timestamp` с TZ-смещением (МСК).
6. Суммы — в валюте продукта (по умолчанию USD), для сравнения между тарифами — `currency_rates`.
7. Клиенты — Android, iOS, Windows, macOS; разбивка везде по `devices.os`.
8. Анализ клиентских логов (гипотезы B, D) проведён на выборке 250 из 926 session-архивов
   (~27%, 204 из ~787 уникальных пользователей) — достаточно для направленных выводов, для
   точных итоговых процентилей рекомендуется полный прогон.

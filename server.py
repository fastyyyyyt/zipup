#!/usr/bin/env python3
"""ZipUp: мини-апп + сервер с кошельком (PearGram Stars). Только стандартная библиотека Python 3.9+.

Запуск:   BOT_TOKEN=токен python3 server.py        (index.html лежит рядом)
Пополнение: createInvoiceLink + successful_payment (XTR), зачисление ровно один раз по charge_id.
Вывод:      sendStars с request_id + опрос getWithdrawalStatus; при expired/ошибке монеты возвращаются.
Баланс и исход всех игр считаются здесь, на сервере (клиенту доверять нельзя, иначе баланс правится в браузере).
"""
import os, sys, json, time, hmac, hashlib, sqlite3, threading, secrets, math, contextlib
import urllib.request, urllib.error, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

E = lambda k, d='': os.environ.get(k, d)
TOKEN = E('BOT_TOKEN')
API_URL = E('API_URL', 'https://my-peargram-bot.duckdns.org/{token}/{method}')
PORT = int(E('PORT', '8080'))
DB_PATH = E('DB', 'zipup.db')
DEV = E('DEV_AUTH', '0') == '1'                    # только для проверки без мессенджера
WEBAPP_URL = E('WEBAPP_URL')                       # публичный адрес мини-аппа (кнопка «Играть» в /start)
WEBHOOK_URL = E('WEBHOOK_URL')                     # если задан: вебхук вместо getUpdates

COINS_PER_STAR = int(E('COINS_PER_STAR', '10'))    # 1 ⭐ = N 🪙
DEP_MIN, DEP_MAX = int(E('DEP_MIN_STARS', '1')), int(E('DEP_MAX_STARS', '100000'))
WD_MIN, WD_MAX = int(E('WD_MIN_STARS', '50')), int(E('WD_MAX_STARS', '50000'))
WD_DAY = int(E('WD_DAY_MAX_STARS', '100000'))      # сколько ⭐ один игрок может вывести за 24 часа
WD_NEED_DEP = E('WD_NEED_DEPOSIT', '1') == '1'     # вывод только после первого пополнения
WAGER_MULT = int(E('WAGER_MULT', '20'))            # бонусные монеты нужно отыграть x раз перед выводом (0 = выкл.)
START_COINS = int(E('START_COINS', '1000'))
DAILY = int(E('DAILY_BONUS', '500'))
MAX_BET = int(E('MAX_BET', '50000'))
PROMO = json.loads(E('PROMOS', '{"ZIPUP": 5000, "START": 1000, "НОВЫЙГОД": 2027}'))
INIT_MAX_AGE = int(E('INITDATA_MAX_AGE', '86400'))
DAY = 24 * 3600
ROCKET_MS = 6000.0                                 # x = exp(t / 6 c)

ITEMS = [('🧸', 'Мишка', 100), ('🌹', 'Роза', 250), ('🎂', 'Торт', 500), ('🚀', 'Ракета', 1000), ('💎', 'Алмаз', 2500),
         ('👑', 'Корона', 6000), ('🍭', 'Леденец', 150), ('💐', 'Букет', 400), ('🏆', 'Кубок', 1800), ('💍', 'Кольцо', 4000),
         ('🦄', 'Единорог', 10000), ('🐉', 'Дракон', 25000)] + [
    ('🎁', 'Эскимо', 60),
    ('🎁', 'Слива', 80),
    ('🎁', 'Пломбир', 90),
    ('🎁', 'Зефирка', 120),
    ('🎁', 'Капкейк', 200),
    ('🎁', 'Мороженое', 300),
    ('🎁', 'Клубника', 450),
    ('🎁', 'Десерт', 700),
    ('🎁', 'Конфеты', 1200),
    ('🎁', 'Бенгальский огонь', 100),
    ('🎁', 'Пряник', 150),
    ('🎁', 'Какао', 200),
    ('🎁', 'Носок', 300),
    ('🎁', 'Варежки', 400),
    ('🎁', 'Шапка Санты', 600),
    ('🎁', 'Снежный шар', 900),
    ('🎁', 'Венок', 1500),
    ('🎁', 'Шампанское', 2500),
    ('🎁', 'Печенье-сердце', 200),
    ('🎁', 'Клавиша', 300),
    ('🎁', 'Сердце', 400),
    ('🎁', 'Love-подарок', 600),
    ('🎁', 'Пионы', 800),
    ('🎁', 'Медальон', 1000),
    ('🎁', 'Восьмёрка роз', 1500),
    ('🎁', 'Роза в колбе', 3000),
    ('🎁', 'Кольцо в коробке', 5000),
    ('🎁', 'Карамель', 200),
    ('🎁', 'Мухомор', 300),
    ('🎁', 'Призрак', 500),
    ('🎁', 'Тыква', 700),
    ('🎁', 'Чёрный кот', 900),
    ('🎁', 'Шляпа ведьмы', 1200),
    ('🎁', 'Котёл', 2000),
    ('🎁', 'Шар судьбы', 3500),
    ('🎁', 'Жнец', 7000),
    ('🎁', 'Очки', 400),
    ('🎁', 'Кокос', 600),
    ('🎁', 'Фламинго', 900),
    ('🎁', 'Сёрф', 1200),
    ('🎁', 'Замок', 1800),
    ('🎁', 'Лягушка', 2500),
    ('🎁', 'Пепе', 5000),
    ('🎁', 'Носки', 500),
    ('🎁', 'Бабочка', 900),
    ('🎁', 'Кепка', 1400),
    ('🎁', 'Рюкзак', 2200),
    ('🎁', 'Цилиндр', 3000),
    ('🎁', 'Духи', 4000),
    ('🎁', 'Туфли', 6000),
    ('🎁', 'Золотые часы', 9000),
    ('🎁', 'Биркин', 15000),
    ('🎁', 'Медаль', 1000),
    ('🎁', 'Звезда', 1800),
    ('🎁', 'Шахматный кубок', 3000),
    ('🎁', 'Шлем', 4500),
    ('🎁', 'Хрустальный кубок', 6000),
    ('🎁', 'Бицепс', 8000),
    ('🎁', 'Статуэтка', 14000),
    ('🎁', 'Световой меч', 25000),
    ('🎁', 'Золотое кольцо', 4000),
    ('🎁', 'Перстень', 7000),
    ('🎁', 'Печатка', 9000),
    ('🎁', 'Сердце-замок', 12000),
    ('🎁', 'Кристалл', 16000),
    ('🎁', 'Кулон', 20000),
    ('🎁', 'Горшок золота', 35000),
    ('🎁', 'Джинн-лампа', 60000),
]
CASES = [
    {'price': 0, 'drops': [({'coins': 10000}, 90), ({'coins': 100000}, 10)]},
    {'price': 200, 'drops': [({'item': 0}, 100 / 3), ({'item': 1}, 100 / 3), ({'item': 2}, 100 / 3)]},
    {'price': 2000, 'drops': [({'item': 3}, 60), ({'item': 4}, 30), ({'item': 5}, 10)]},
    {'price': 300, 'drops': [({'item': 12}, 15.58), ({'item': 13}, 14.34), ({'item': 14}, 13.85), ({'item': 15}, 12.74), ({'item': 16}, 10.97), ({'item': 17}, 9.75), ({'item': 18}, 8.66), ({'item': 19}, 7.61), ({'item': 20}, 6.5)]},
    {'price': 500, 'drops': [({'item': 21}, 20.92), ({'item': 22}, 17.05), ({'item': 23}, 14.75), ({'item': 24}, 12.02), ({'item': 25}, 10.4), ({'item': 26}, 8.48), ({'item': 27}, 6.91), ({'item': 28}, 5.34), ({'item': 29}, 4.13)]},
    {'price': 800, 'drops': [({'item': 30}, 24.92), ({'item': 31}, 18.71), ({'item': 32}, 15.27), ({'item': 33}, 11.47), ({'item': 34}, 9.37), ({'item': 35}, 8.0), ({'item': 36}, 6.01), ({'item': 37}, 3.68), ({'item': 38}, 2.57)]},
    {'price': 1000, 'drops': [({'item': 39}, 24.66), ({'item': 40}, 19.19), ({'item': 41}, 14.0), ({'item': 42}, 11.37), ({'item': 43}, 9.74), ({'item': 44}, 8.15), ({'item': 45}, 5.94), ({'item': 46}, 4.21), ({'item': 47}, 2.74)]},
    {'price': 1500, 'drops': [({'item': 48}, 22.29), ({'item': 49}, 18.73), ({'item': 50}, 15.73), ({'item': 51}, 13.9), ({'item': 52}, 11.68), ({'item': 53}, 10.14), ({'item': 54}, 7.53)]},
    {'price': 3000, 'drops': [({'item': 55}, 24.97), ({'item': 56}, 18.0), ({'item': 57}, 14.07), ({'item': 58}, 10.93), ({'item': 59}, 9.2), ({'item': 60}, 7.84), ({'item': 61}, 6.25), ({'item': 62}, 4.99), ({'item': 63}, 3.75)]},
    {'price': 5000, 'drops': [({'item': 64}, 28.25), ({'item': 65}, 19.66), ({'item': 66}, 14.34), ({'item': 67}, 11.16), ({'item': 68}, 9.35), ({'item': 69}, 7.83), ({'item': 70}, 5.54), ({'item': 71}, 3.87)]},
    {'price': 15000, 'drops': [({'item': 72}, 24.75), ({'item': 73}, 17.45), ({'item': 74}, 14.92), ({'item': 75}, 12.46), ({'item': 76}, 10.41), ({'item': 77}, 9.06), ({'item': 78}, 6.39), ({'item': 79}, 4.56)]},
]

RNG = secrets.SystemRandom()
LOCK = threading.RLock()
db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
db.execute('PRAGMA journal_mode=WAL')
db.executescript('''
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, coins INTEGER NOT NULL DEFAULT 0, wager_need INTEGER NOT NULL DEFAULT 0,
  day TEXT DEFAULT '', free_ts INTEGER DEFAULT 0, dep_stars INTEGER DEFAULT 0, created INTEGER);
CREATE TABLE IF NOT EXISTS inv(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, item INTEGER);
CREATE INDEX IF NOT EXISTS inv_uid ON inv(uid);
CREATE TABLE IF NOT EXISTS promos(uid INTEGER, code TEXT, PRIMARY KEY(uid, code));
CREATE TABLE IF NOT EXISTS payments(charge TEXT PRIMARY KEY, uid INTEGER, stars INTEGER, coins INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS withdrawals(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, stars INTEGER, coins INTEGER,
  req TEXT UNIQUE, status TEXT, ts INTEGER, upd INTEGER, note TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS wd_uid ON withdrawals(uid, id);
CREATE TABLE IF NOT EXISTS rocket(uid INTEGER PRIMARY KEY, stake INTEGER, boom REAL, t0 REAL, state TEXT);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
''')
if 'username' not in [r[1] for r in db.execute('PRAGMA table_info(users)')]:   # миграция старой базы
    db.execute("ALTER TABLE users ADD COLUMN username TEXT DEFAULT ''")
db.executescript('''
CREATE TABLE IF NOT EXISTS bans(uname TEXT PRIMARY KEY, uid INTEGER, admin INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS admin_log(id INTEGER PRIMARY KEY AUTOINCREMENT, admin INTEGER, action TEXT, target TEXT, amount INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS balance_backup(ts INTEGER, uid INTEGER, coins INTEGER, wager_need INTEGER);
CREATE TABLE IF NOT EXISTS promo_codes(code TEXT PRIMARY KEY, amount INTEGER NOT NULL);
''')
if not db.execute("SELECT 1 FROM meta WHERE k='promo_seeded'").fetchone():    # один раз переносим промокоды из PROMOS
    db.executemany('INSERT OR IGNORE INTO promo_codes(code,amount) VALUES(?,?)', [(k.upper(), int(v)) for k, v in PROMO.items()])
    db.execute("INSERT INTO meta(k,v) VALUES('promo_seeded','1')")

ADMINS = {1780244005, 1780244224}
ONLINE_SEC = 60                                    # в сети = был запрос за последние N секунд
SEEN = {}                                          # uid -> время последнего запроса


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


@contextlib.contextmanager
def tx():
    with LOCK:
        db.execute('BEGIN IMMEDIATE')
        try:
            yield
            db.execute('COMMIT')
        except BaseException:
            db.execute('ROLLBACK')
            raise


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


# ---------------- Bot API (PearGram) ----------------
class BotError(Exception):
    """Сервер Bot API ответил отказом: операция точно не выполнена."""


class BotNet(Exception):
    """Сеть/таймаут/5xx: неизвестно, дошёл ли запрос."""


def bot(method, _t=20, **params):
    url = API_URL.format(token=TOKEN, method=method)
    req = urllib.request.Request(url, json.dumps(params).encode(), {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=_t) as r:
            j = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code >= 500:
            raise BotNet('HTTP %s' % e.code)
        try:
            j = json.load(e)
        except Exception:
            j = {'ok': False, 'description': 'HTTP %s' % e.code}
    except Exception as e:
        raise BotNet(str(e))
    if isinstance(j, dict) and j.get('ok') is False:
        raise BotError(str(j.get('description') or j.get('error') or j.get('error_code') or j))
    return j.get('result', j) if isinstance(j, dict) else j


# ---------------- Пользователи ----------------
def now():
    return int(time.time())


def ensure_user(uid, name=''):
    with LOCK:
        if db.execute('SELECT 1 FROM users WHERE id=?', (uid,)).fetchone():
            if name:
                db.execute('UPDATE users SET name=? WHERE id=?', (name[:60], uid))
            return
        db.execute('INSERT OR IGNORE INTO users(id,name,coins,wager_need,created) VALUES(?,?,?,?,?)',
                   (uid, name[:60], START_COINS, START_COINS * WAGER_MULT, now()))


def set_username(uid, uname):
    uname = (uname or '').lower()
    if not uname:
        return
    with LOCK:
        db.execute("UPDATE users SET username='' WHERE username=? AND id<>?", (uname, uid))
        db.execute('UPDATE users SET username=? WHERE id=?', (uname, uid))


def is_banned(uid, uname=''):
    """Бан по юзернейму; после первой встречи привязывается к ID, смена ника не спасает."""
    if uid in ADMINS:
        return False
    with LOCK:
        if db.execute('SELECT 1 FROM bans WHERE uid=?', (uid,)).fetchone():
            return True
        uname = (uname or '').lower()
        if uname and db.execute('SELECT 1 FROM bans WHERE uname=? AND uid IS NULL', (uname,)).fetchone():
            db.execute('UPDATE bans SET uid=? WHERE uname=?', (uid, uname))
            return True
    return False


# ---------------- Админка ----------------
def parse_target(b):
    t = str(b.get('target', '')).strip().lstrip('@').lower()
    if t.startswith('https://t.me/'):
        t = t[13:]
    if not t:
        raise ApiError('Введите @юзернейм или ID')
    return t


def find_user(t):
    col = 'id' if t.isdigit() else 'username'
    r = db.execute('SELECT id,coins FROM users WHERE %s=?' % col, (int(t) if t.isdigit() else t,)).fetchone()
    if not r:
        raise ApiError('Игрок не найден: он должен хотя бы раз открыть мини-апп или написать боту')
    return r


def audit(admin, action, target='', amount=0):
    db.execute('INSERT INTO admin_log(admin,action,target,amount,ts) VALUES(?,?,?,?,?)', (admin, action, target, amount, now()))
    log('админ', admin, action, target, amount)


def admin_overview(msg=''):
    with LOCK:
        t = time.time()
        ids = sorted((u for u, ts in list(SEEN.items()) if t - ts < ONLINE_SEC), key=lambda u: -SEEN[u])
        online = []
        for u in ids[:200]:
            r = db.execute('SELECT name,username,coins FROM users WHERE id=?', (u,)).fetchone()
            if r:
                online.append({'id': u, 'name': r[0], 'username': r[1], 'coins': r[2]})
        bans = [{'uname': r[0], 'uid': r[1]} for r in db.execute('SELECT uname,uid FROM bans ORDER BY ts DESC')]
        total, coins = db.execute('SELECT COUNT(*), COALESCE(SUM(coins),0) FROM users').fetchone()
    with LOCK:
        promos = [{'code': r[0], 'amount': r[1], 'uses': r[2]} for r in db.execute(
            'SELECT c.code, c.amount, (SELECT COUNT(*) FROM promos p WHERE p.code=c.code) FROM promo_codes c ORDER BY c.code')]
    return {'msg': msg, 'promos': promos, 'online_count': len(ids), 'online': online, 'bans': bans, 'users': total, 'coins': coins}


def api_admin(uid, b):
    action = b.get('action', 'overview')
    if action == 'overview':
        return admin_overview()
    with tx():
        if action == 'ban':
            t = parse_target(b)
            if t.isdigit():
                tid, key = int(t), t
            else:
                r = db.execute('SELECT id FROM users WHERE username=?', (t,)).fetchone()
                tid, key = (r[0] if r else None), t
            if tid in ADMINS:
                raise ApiError('Админа забанить нельзя')
            db.execute('INSERT OR REPLACE INTO bans(uname,uid,admin,ts) VALUES(?,?,?,?)', (key, tid, uid, now()))
            if tid:
                SEEN.pop(tid, None)
            msg = 'Забанен ' + key + ('' if tid else ' (сработает, когда он зайдёт)')
            audit(uid, action, key)
        elif action == 'unban':
            t = parse_target(b)
            r = db.execute('SELECT id FROM users WHERE username=?', (t,)).fetchone()
            tid = int(t) if t.isdigit() else (r[0] if r else -1)
            if not db.execute('DELETE FROM bans WHERE uname=? OR uid=?', (t, tid)).rowcount:
                raise ApiError('Такого бана нет')
            msg = 'Разбанен ' + t
            audit(uid, action, t)
        elif action in ('give', 'take', 'zero'):
            t = parse_target(b)
            tid, have = find_user(t)
            amount = 0
            if action != 'zero':
                try:
                    amount = int(b.get('amount'))
                except Exception:
                    raise ApiError('Введите сумму')
                if not 1 <= amount <= 10 ** 9:
                    raise ApiError('Сумма от 1 до 1 000 000 000')
            if action == 'give':
                if b.get('wager'):
                    add_bonus(tid, amount)
                else:
                    db.execute('UPDATE users SET coins=coins+? WHERE id=?', (amount, tid))
            elif action == 'take':
                amount = min(amount, have)
                db.execute('UPDATE users SET coins=coins-? WHERE id=?', (amount, tid))
            else:
                amount = have
                db.execute('UPDATE users SET coins=0, wager_need=0 WHERE id=?', (tid,))
                db.execute("UPDATE rocket SET state='done' WHERE uid=?", (tid,))
            new = db.execute('SELECT coins FROM users WHERE id=?', (tid,)).fetchone()[0]
            msg = '%s: баланс %d → %d' % (t, have, new)
            audit(uid, action, str(tid), amount)
        elif action == 'zero_all':
            if str(b.get('confirm', '')).strip().upper() != 'ОБНУЛИТЬ':
                raise ApiError('Для подтверждения введите слово ОБНУЛИТЬ')
            db.execute('INSERT INTO balance_backup SELECT ?,id,coins,wager_need FROM users', (now(),))
            n = db.execute('UPDATE users SET coins=0, wager_need=0').rowcount
            db.execute("UPDATE rocket SET state='done'")
            msg = 'Обнулены балансы игроков: %d' % n
            audit(uid, action, 'all', n)
        elif action == 'promo_add':
            code = str(b.get('pcode', '')).strip().upper()
            if not 2 <= len(code) <= 32 or len(code.split()) != 1:
                raise ApiError('Код: от 2 до 32 символов без пробелов')
            try:
                amount = int(b.get('pamount'))
            except Exception:
                raise ApiError('Введите награду в монетах')
            if not 1 <= amount <= 10 ** 9:
                raise ApiError('Награда от 1 до 1 000 000 000')
            db.execute('INSERT OR REPLACE INTO promo_codes(code,amount) VALUES(?,?)', (code, amount))
            msg = 'Промокод %s: %d монет' % (code, amount)
            audit(uid, action, code, amount)
        elif action == 'promo_del':
            code = str(b.get('target', '')).upper()
            db.execute('DELETE FROM promo_codes WHERE code=?', (code,))
            db.execute('DELETE FROM promos WHERE code=?', (code,))
            msg = 'Удалён промокод ' + code
            audit(uid, action, code)
        elif action == 'promo_clear':
            db.execute('DELETE FROM promo_codes')
            db.execute('DELETE FROM promos')
            msg = 'Все промокоды удалены'
            audit(uid, action)
        elif action == 'promo_reset':
            db.execute('DELETE FROM promos')
            msg = 'Активации сброшены: коды можно ввести заново'
            audit(uid, action)
        else:
            raise ApiError('Неизвестное действие')
    return admin_overview(msg)


def add_bonus(uid, coins):
    """Бесплатные монеты: растут и баланс, и «отыграть перед выводом»."""
    db.execute('UPDATE users SET coins=coins+?, wager_need=wager_need+? WHERE id=?', (coins, coins * WAGER_MULT, uid))


def wager(uid, stake):
    db.execute('UPDATE users SET wager_need=MAX(0, wager_need-?) WHERE id=?', (stake, uid))


def inv_list(uid):
    return [{'id': r[0], 'item': r[1]} for r in db.execute('SELECT id,item FROM inv WHERE uid=? ORDER BY id', (uid,))]


def state(uid):
    with LOCK:
        u = db.execute('SELECT name,coins,wager_need,day,free_ts,dep_stars FROM users WHERE id=?', (uid,)).fetchone()
        wd = [dict(id=r[0], stars=r[1], status=r[2], ts=r[3], note=r[4]) for r in
              db.execute('SELECT id,stars,status,ts,note FROM withdrawals WHERE uid=? ORDER BY id DESC LIMIT 15', (uid,))]
        dep = [dict(stars=r[0], ts=r[1]) for r in
               db.execute('SELECT stars,ts FROM payments WHERE uid=? ORDER BY ts DESC LIMIT 15', (uid,))]
        wd_open = db.execute("SELECT 1 FROM withdrawals WHERE uid=? AND status IN ('sending','pending','unknown')", (uid,)).fetchone()
        used = db.execute('SELECT COALESCE(SUM(stars),0) FROM withdrawals WHERE uid=? AND ts>? AND status IN '
                          "('sending','pending','unknown','paid')", (uid, now() - DAY)).fetchone()[0]
        return {'id': uid, 'is_admin': uid in ADMINS, 'name': u[0], 'coins': u[1], 'wager_need': u[2], 'inv': inv_list(uid),
                'daily_ok': u[3] != time.strftime('%Y-%m-%d', time.gmtime()), 'daily': DAILY,
                'free_in': max(0, u[4] + DAY - now()), 'dep_stars': u[5], 'wd': wd, 'dep': dep, 'wd_open': bool(wd_open),
                'cfg': {'rate': COINS_PER_STAR, 'dep_min': DEP_MIN, 'dep_max': DEP_MAX, 'wd_min': WD_MIN, 'wd_max': WD_MAX,
                        'wd_day_left': max(0, WD_DAY - used), 'need_dep': WD_NEED_DEP, 'wager_mult': WAGER_MULT,
                        'max_bet': MAX_BET}}


# ---------------- Пополнение ----------------
def api_invoice(uid, b):
    try:
        stars = int(b.get('stars'))
    except Exception:
        raise ApiError('Введите сумму в ⭐')
    if not DEP_MIN <= stars <= DEP_MAX:
        raise ApiError('Сумма от %d до %d ⭐' % (DEP_MIN, DEP_MAX))
    inv = dict(title='Пополнение ZipUp', description='%d ⭐ = %d монет' % (stars, stars * COINS_PER_STAR),
               payload='dep:%d:%s' % (uid, secrets.token_hex(4)), provider_token='', currency='XTR',
               prices=[{'label': '%d монет' % (stars * COINS_PER_STAR), 'amount': stars}])
    try:
        return {'link': bot('createInvoiceLink', **inv)}
    except BotError as e:
        if 'METHOD' not in str(e).upper():
            raise ApiError('Не удалось создать счёт: %s' % e, 502)
    except BotNet:
        raise ApiError('Платёжный сервер не отвечает, попробуйте позже', 502)
    try:                                           # запасной путь: счёт сообщением в чат с ботом
        bot('sendInvoice', chat_id=uid, **inv)
    except (BotError, BotNet) as e:
        raise ApiError('Пополнение недоступно: %s' % e, 502)
    return {'sent': True}


def credit_payment(uid, stars, charge):
    """Зачисление ровно один раз: charge_id уникален."""
    coins = stars * COINS_PER_STAR
    with tx():
        ensure_user(uid)
        try:
            db.execute('INSERT INTO payments(charge,uid,stars,coins,ts) VALUES(?,?,?,?,?)', (charge, uid, stars, coins, now()))
        except sqlite3.IntegrityError:
            return None
        db.execute('UPDATE users SET coins=coins+?, dep_stars=dep_stars+? WHERE id=?', (coins, stars, uid))
    log('пополнение', uid, stars, '⭐ ->', coins, 'монет')
    return coins


def pre_checkout_error(q):
    try:
        stars = int(q.get('total_amount'))
    except Exception:
        return 'Неверная сумма'
    if q.get('currency') != 'XTR' or not str(q.get('invoice_payload', '')).startswith('dep:'):
        return 'Неверный платёж'
    if not DEP_MIN <= stars <= DEP_MAX:
        return 'Сумма от %d до %d ⭐' % (DEP_MIN, DEP_MAX)
    return None


# ---------------- Вывод ----------------
FAIL_CODES = ('AMOUNT_INVALID', 'USER_ID_INVALID', 'RECIPIENT_IS_BOT_OWNER', 'REQUEST_ID_INVALID', 'BALANCE_TOO_LOW',
              'OWNER_MESSAGE_FAILED')
OPEN = ('sending', 'pending', 'unknown')


def wd_status(r):
    if isinstance(r, dict):
        for src in (r, r.get('withdrawal') if isinstance(r.get('withdrawal'), dict) else {}):
            s = str(src.get('status', '')).lower()
            if s in ('paid', 'pending', 'expired'):
                return s
    return None


def wd_refund(wid, status, note=''):
    """Вернуть монеты (один раз): только из незавершённых состояний."""
    with tx():
        r = db.execute('SELECT uid,coins,status FROM withdrawals WHERE id=?', (wid,)).fetchone()
        if not r or r[2] not in OPEN:
            return False
        db.execute('UPDATE withdrawals SET status=?, note=?, upd=? WHERE id=?', (status, note[:200], now(), wid))
        db.execute('UPDATE users SET coins=coins+? WHERE id=?', (r[1], r[0]))
    log('вывод #%s не выполнен (%s), монеты возвращены: %s' % (wid, status, note))
    return True


def wd_set(wid, status, note=''):
    with tx():
        db.execute("UPDATE withdrawals SET status=?, note=?, upd=? WHERE id=? AND status IN ('sending','pending','unknown')",
                   (status, note[:200], now(), wid))


def wd_apply(wid, st):
    if st == 'paid':
        wd_set(wid, 'paid')
        log('вывод #%s выплачен' % wid)
    elif st == 'expired':
        wd_refund(wid, 'expired', 'срок подтверждения истёк')
    else:
        wd_set(wid, 'pending')


def wd_send(wid):
    """Отправить (или безопасно повторить с тем же request_id) выплату."""
    r = db.execute('SELECT uid,stars,req,status FROM withdrawals WHERE id=?', (wid,)).fetchone()
    if not r or r[3] not in OPEN:
        return
    uid, stars, req, _ = r
    try:
        res = bot('sendStars', user_id=uid, amount=stars, request_id=req, message='Вывод ZipUp')
    except BotError as e:
        if any(c in str(e) for c in FAIL_CODES):
            wd_refund(wid, 'failed', str(e))
        else:
            wd_set(wid, 'unknown', str(e))
        return
    except BotNet as e:
        wd_set(wid, 'unknown', str(e))
        return
    st = wd_status(res)
    if st is None:                                 # ответ без статуса: уточняем
        try:
            st = wd_status(bot('getWithdrawalStatus', request_id=req))
        except (BotError, BotNet):
            st = None
    wd_apply(wid, st or 'pending')


def wd_check(wid):
    r = db.execute('SELECT req,status FROM withdrawals WHERE id=?', (wid,)).fetchone()
    if not r or r[1] not in OPEN:
        return
    try:
        st = wd_status(bot('getWithdrawalStatus', request_id=r[0]))
    except BotError as e:
        if 'WITHDRAWAL_NOT_FOUND' in str(e):
            return wd_send(wid)                    # запрос до сервера не дошёл: повторяем с тем же request_id
        return
    except BotNet:
        return
    if st:
        wd_apply(wid, st)


def api_withdraw(uid, b):
    try:
        stars = int(b.get('stars'))
    except Exception:
        raise ApiError('Введите сумму в ⭐')
    if not WD_MIN <= stars <= WD_MAX:
        raise ApiError('Вывод от %d до %d ⭐' % (WD_MIN, WD_MAX))
    coins = stars * COINS_PER_STAR
    with tx():
        u = db.execute('SELECT coins,wager_need,dep_stars FROM users WHERE id=?', (uid,)).fetchone()
        if db.execute("SELECT 1 FROM withdrawals WHERE uid=? AND status IN ('sending','pending','unknown')", (uid,)).fetchone():
            raise ApiError('У вас уже есть выплата в обработке')
        if WD_NEED_DEP and u[2] <= 0:
            raise ApiError('Вывод доступен после первого пополнения')
        if u[1] > 0:
            raise ApiError('Сначала отыграйте бонус: осталось поставить %d 🪙' % u[1])
        if u[0] < coins:
            raise ApiError('Не хватает монет: нужно %d 🪙' % coins)
        used = db.execute("SELECT COALESCE(SUM(stars),0) FROM withdrawals WHERE uid=? AND ts>? AND status IN "
                          "('sending','pending','unknown','paid')", (uid, now() - DAY)).fetchone()[0]
        if used + stars > WD_DAY:
            raise ApiError('Дневной лимит вывода: осталось %d ⭐' % max(0, WD_DAY - used))
        db.execute('UPDATE users SET coins=coins-? WHERE id=?', (coins, uid))
        req = 'zu-%d-%s' % (uid, secrets.token_hex(6))
        wid = db.execute("INSERT INTO withdrawals(uid,stars,coins,req,status,ts,upd) VALUES(?,?,?,?,'sending',?,?)",
                         (uid, stars, coins, req, now(), now())).lastrowid
    log('вывод #%s создан' % wid, uid, stars, '⭐')
    wd_send(wid)                                   # сетевой вызов вне блокировки
    s = state(uid)
    row = next((x for x in s['wd'] if x['id'] == wid), None)
    return {'state': s, 'status': row['status'] if row else 'unknown'}


def reconcile_loop():
    while True:
        time.sleep(float(E('RECONCILE_S', '15')))
        try:
            rows = db.execute("SELECT id,status,upd FROM withdrawals WHERE status IN ('sending','pending','unknown')").fetchall()
            for wid, st, upd in rows:
                if st == 'sending' and now() - upd < 60:
                    continue                       # запрос ещё в пути
                wd_check(wid)
        except Exception as e:
            log('reconcile:', e)


# ---------------- Игры (исход считает сервер) ----------------
def crash_point():
    r = RNG.random()
    return min(10.0, max(1.0, math.floor(95 / (1 - r)) / 100))   # RTP 95%, от x1.00 до x10.00


def rocket_x(row):
    el = max(0.0, time.time() - row[3])
    return min(row[2], math.exp(el * 1000 / ROCKET_MS)), el


def rocket_settle(uid):
    """Если раунд уже взорвался без вывода, закрыть его. Вернёт строку раунда или None."""
    row = db.execute('SELECT stake,state,boom,t0 FROM rocket WHERE uid=?', (uid,)).fetchone()
    if row and row[1] == 'fly':
        x, _ = rocket_x((0, 0, row[2], row[3]))
        if x >= row[2]:
            db.execute("UPDATE rocket SET state='done' WHERE uid=?", (uid,))
    return row


def api_rocket_start(uid, b):
    try:
        stake = int(b.get('stake'))
    except Exception:
        raise ApiError('Введите ставку')
    if not 1 <= stake <= MAX_BET:
        raise ApiError('Ставка от 1 до %d 🪙' % MAX_BET)
    with tx():
        r = rocket_settle(uid)
        r = db.execute('SELECT state FROM rocket WHERE uid=?', (uid,)).fetchone()
        if r and r[0] == 'fly':
            raise ApiError('Раунд уже идёт')
        c = db.execute('SELECT coins FROM users WHERE id=?', (uid,)).fetchone()[0]
        if c < stake:
            raise ApiError('Не хватает монет')
        db.execute('UPDATE users SET coins=coins-? WHERE id=?', (stake, uid))
        wager(uid, stake)
        t0 = time.time()
        db.execute('INSERT OR REPLACE INTO rocket(uid,stake,boom,t0,state) VALUES(?,?,?,?,?)', (uid, stake, crash_point(), t0, 'fly'))
    s = state(uid)
    return {'stake': stake, 'elapsed': 0.0, 'coins': s['coins'], 'wager_need': s['wager_need']}


def api_rocket_state(uid, b):
    with tx():
        row = db.execute('SELECT stake,state,boom,t0 FROM rocket WHERE uid=?', (uid,)).fetchone()
        if not row or row[1] != 'fly':
            return {'active': False}
        x, el = rocket_x(row)
        if x >= row[2]:
            db.execute("UPDATE rocket SET state='done' WHERE uid=?", (uid,))
            return {'active': True, 'crashed': True, 'boom': row[2], 'stake': row[0]}
        return {'active': True, 'crashed': False, 'x': x, 'elapsed': el, 'stake': row[0]}


def api_rocket_cash(uid, b):
    with tx():
        row = db.execute('SELECT stake,state,boom,t0 FROM rocket WHERE uid=?', (uid,)).fetchone()
        if not row or row[1] != 'fly':
            raise ApiError('Нет активного раунда')
        x, _ = rocket_x(row)
        db.execute("UPDATE rocket SET state='done' WHERE uid=?", (uid,))
        if x >= row[2]:
            return {'crashed': True, 'boom': row[2]}
        win = int(math.floor(row[0] * x))
        db.execute('UPDATE users SET coins=coins+? WHERE id=?', (win, uid))
    return {'crashed': False, 'win': win, 'x': x, 'boom': row[2], 'coins': state(uid)['coins']}


def api_case_open(uid, b):
    try:
        n = int(b.get('case'))
        c = CASES[n]
    except Exception:
        raise ApiError('Нет такого кейса')
    with tx():
        u = db.execute('SELECT coins,free_ts FROM users WHERE id=?', (uid,)).fetchone()
        if c['price'] == 0 and u[1] + DAY > now():
            raise ApiError('Бесплатный кейс будет доступен через %d ч %d мин' % ((u[1] + DAY - now()) // 3600, (u[1] + DAY - now()) % 3600 // 60))
        if u[0] < c['price']:
            raise ApiError('Не хватает монет')
        r = RNG.random() * 100
        prize = next((p for p, w in c['drops'] if (r := r - w) < 0), c['drops'][-1][0])
        if c['price']:
            db.execute('UPDATE users SET coins=coins-? WHERE id=?', (c['price'], uid))
            wager(uid, c['price'])
        else:
            db.execute('UPDATE users SET free_ts=? WHERE id=?', (now(), uid))
        if 'coins' in prize:
            add_bonus(uid, prize['coins'])
        else:
            db.execute('INSERT INTO inv(uid,item) VALUES(?,?)', (uid, prize['item']))
    return {'prize': prize, 'state': state(uid)}


def api_upgrade(uid, b):
    try:
        iid, to = int(b.get('inv')), int(b.get('to'))
        target = ITEMS[to]
    except Exception:
        raise ApiError('Выберите подарок и цель')
    with tx():
        row = db.execute('SELECT item FROM inv WHERE id=? AND uid=?', (iid, uid)).fetchone()
        if not row:
            raise ApiError('Подарка нет')
        if target[2] <= ITEMS[row[0]][2]:
            raise ApiError('Цель должна быть дороже')
        chance = ITEMS[row[0]][2] / target[2] * 0.95
        r = RNG.random()
        win = r < chance
        if win:
            db.execute('UPDATE inv SET item=? WHERE id=?', (to, iid))
        else:
            db.execute('DELETE FROM inv WHERE id=?', (iid,))
    return {'win': win, 'r': r, 'chance': chance, 'state': state(uid)}


def api_daily(uid, b):
    today = time.strftime('%Y-%m-%d', time.gmtime())
    with tx():
        if db.execute('SELECT day FROM users WHERE id=?', (uid,)).fetchone()[0] == today:
            raise ApiError('Бонус уже получен сегодня')
        db.execute('UPDATE users SET day=? WHERE id=?', (today, uid))
        add_bonus(uid, DAILY)
    return {'state': state(uid)}


def api_promo(uid, b):
    code = str(b.get('code', '')).strip().upper()
    with tx():
        row = db.execute('SELECT amount FROM promo_codes WHERE code=?', (code,)).fetchone()
        if not row:
            raise ApiError('Такого промокода нет')
        try:
            db.execute('INSERT INTO promos(uid,code) VALUES(?,?)', (uid, code))
        except sqlite3.IntegrityError:
            raise ApiError('Этот промокод уже активирован')
        add_bonus(uid, row[0])
    return {'added': row[0], 'state': state(uid)}


ROUTES = {'/api/me': lambda uid, b: state(uid), '/api/deposit/invoice': api_invoice, '/api/withdraw': api_withdraw,
          '/api/rocket/start': api_rocket_start, '/api/rocket/state': api_rocket_state, '/api/rocket/cash': api_rocket_cash,
          '/api/case/open': api_case_open, '/api/upgrade': api_upgrade, '/api/daily': api_daily, '/api/promo': api_promo,
          '/api/ping': lambda uid, b: {'ok': True}, '/api/admin': api_admin}


# ---------------- Авторизация и HTTP ----------------
def verify_init(init):
    d = dict(urllib.parse.parse_qsl(init, keep_blank_values=True))
    h = d.pop('hash', '')
    if not h or not TOKEN:
        return None
    dcs = '\n'.join('%s=%s' % (k, v) for k, v in sorted(d.items()))
    secret = hmac.new(b'WebAppData', TOKEN.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest(), h):
        return None
    try:
        if time.time() - int(d.get('auth_date', 0)) > INIT_MAX_AGE:
            return None
        u = json.loads(d.get('user', '{}') or '{}')
    except ValueError:
        return None
    return (int(u['id']), u.get('first_name', ''), u.get('username', '')) if u.get('id') else None


HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = '/hook/' + hashlib.sha256((TOKEN or 'x').encode()).hexdigest()[:20]


class H(BaseHTTPRequestHandler):
    server_version = 'ZipUp'

    def log_message(self, *a):
        pass

    def send(self, code, obj, ctype='application/json; charset=utf-8'):
        data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split('?')[0] in ('/', '/index.html'):
            with open(os.path.join(HERE, 'index.html'), 'rb') as f:
                return self.send(200, f.read(), 'text/html; charset=utf-8')
        self.send(404, {'error': 'not found'})

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(min(n, 65536)) or b'{}')
        except Exception:
            return self.send(400, {'error': 'bad json'})
        if self.path == HOOK and WEBHOOK_URL:
            threading.Thread(target=handle_update, args=(body,), daemon=True).start()
            return self.send(200, {'ok': True})
        fn = ROUTES.get(self.path)
        if not fn:
            return self.send(404, {'error': 'not found'})
        who = verify_init(self.headers.get('X-Init-Data', ''))
        signed = bool(who)                         # админка работает только с настоящей подписью
        if not who and DEV and self.headers.get('X-Dev-User', '').isdigit():
            who = (int(self.headers['X-Dev-User']), 'dev', '')
        if not who:
            raw = self.headers.get('X-Init-Data', '')
            d = dict(urllib.parse.parse_qsl(raw, keep_blank_values=True))
            log('вход отклонён: длина initData', len(raw), '| поля:', sorted(d), '| возраст, с:',
                now() - int(d['auth_date']) if d.get('auth_date', '').isdigit() else '?')
            return self.send(401, {'error': 'Откройте игру из мессенджера'})
        try:
            wid, name, uname = who
            if is_banned(wid, uname):
                SEEN.pop(wid, None)
                return self.send(403, {'error': 'banned', 'banned': True})
            if self.path == '/api/admin' and not (signed and wid in ADMINS):
                return self.send(403, {'error': 'Нет доступа'})
            ensure_user(wid, name)
            set_username(wid, uname)
            SEEN[wid] = time.time()
            self.send(200, fn(wid, body))
        except ApiError as e:
            self.send(e.code, {'error': e.msg})
        except Exception as e:
            log('ошибка', self.path, repr(e))
            self.send(500, {'error': 'Ошибка сервера'})


# ---------------- Обновления бота: платежи ----------------
def handle_update(u):
    try:
        q = u.get('pre_checkout_query')
        if q:
            f = q.get('from') or {}
            err = 'Оплата недоступна' if is_banned(f.get('id'), f.get('username')) else pre_checkout_error(q)
            bot('answerPreCheckoutQuery', pre_checkout_query_id=q['id'], ok=not err, **({'error_message': err} if err else {}))
            return
        m = u.get('message') or {}
        sp = m.get('successful_payment')
        f = m.get('from') or {}
        banned = bool(f.get('id')) and is_banned(int(f['id']), f.get('username'))
        if banned and not sp:                      # забаненному бот не отвечает
            return
        if f.get('id'):
            set_username(int(f['id']), f.get('username'))
        if sp:
            if sp.get('currency') == 'XTR' and str(sp.get('invoice_payload', '')).startswith('dep:'):
                charge = sp.get('telegram_payment_charge_id') or sp.get('provider_payment_charge_id')
                uid = (m.get('from') or {}).get('id')
                if charge and uid:
                    c = credit_payment(int(uid), int(sp['total_amount']), str(charge))
                    if c and not banned:
                        try:
                            bot('sendMessage', chat_id=uid, text='Зачислено %d монет. Удачной игры!' % c)
                        except (BotError, BotNet):
                            pass
            return
        t = (m.get('text') or '').strip()
        if t.startswith('/start') and m.get('chat'):
            kw = {}
            if WEBAPP_URL:
                kw['reply_markup'] = {'inline_keyboard': [[{'text': 'Играть', 'web_app': {'url': WEBAPP_URL}}]]}
            try:
                bot('sendMessage', chat_id=m['chat']['id'], text='ZipUp: игры, кейсы и кошелёк. Откройте мини-апп.', **kw)
            except (BotError, BotNet):
                pass
    except (BotError, BotNet) as e:
        log('update:', e)
    except Exception as e:
        log('update ошибка:', repr(e))


def poll():
    off = int((db.execute("SELECT v FROM meta WHERE k='off'").fetchone() or ['0'])[0])
    while True:
        try:
            ups = bot('getUpdates', _t=45, timeout=25, offset=off, allowed_updates=['message', 'pre_checkout_query'])
            for u in ups or []:
                handle_update(u)
                off = u['update_id'] + 1
                with LOCK:
                    db.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('off',?)", (str(off),))
        except (BotError, BotNet) as e:
            log('getUpdates:', e)
            time.sleep(3)
        except Exception as e:
            log('poll ошибка:', repr(e))
            time.sleep(3)


def main():
    if not TOKEN and not DEV:
        sys.exit('Задайте BOT_TOKEN (или DEV_AUTH=1 для проверки)')
    threading.Thread(target=reconcile_loop, daemon=True).start()
    if DEV:
        log('ВНИМАНИЕ: DEV_AUTH=1 отключает проверку входа. Только для проверки, не для боевого запуска!')
    if TOKEN:
        if WEBHOOK_URL:
            bot('setWebhook', url=WEBHOOK_URL.rstrip('/') + HOOK, allowed_updates=['message', 'pre_checkout_query'])
        else:
            try:
                bot('deleteWebhook')
            except (BotError, BotNet):
                pass
            threading.Thread(target=poll, daemon=True).start()
    log('ZipUp на порту', PORT, '| API:', API_URL.split('{')[0])
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
"""
Parser Tarser — интерфейс (Streamlit Community Cloud).
Secrets: SUPABASE_URL, SUPABASE_SERVICE_KEY, APP_PASSWORD (нужен только для первичного создания администратора).
Требуется streamlit >= 1.37. Перед запуском выполнить app_patch.sql.
"""
import base64
import io
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auth_utils import SESSION_DAYS, hash_password, new_token, token_hash, verify_password  # noqa: E402
from styles import build_css, html_table  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
APP_NAME = "Parser Tarser"
COOKIE_SESSION, COOKIE_THEME = "pt_session", "pt_theme"
MAX_ROWS = 500
ONLINE_SECONDS = 90
RESULT_DAYS = 7
MSK = timezone(timedelta(hours=3))
ASTA_RE = re.compile(r"ASTA\d+", re.I)
ACTIVE = ("queued", "running")
STATUS_RU = {"queued": "в очереди", "running": "в работе", "done": "готово",
             "failed": "ошибка", "cancelled": "отменена"}

FIELD_GROUPS = {
    "Основное": ["Автор", "Название", "Ссылка", "Тип книги", "Наличие пары", "Серия"],
    "Описание": ["Продающий текст", "Аннотация", "Теги", "Год выхода", "Кол-во страниц", "Переводчики"],
    "Права и продажа": ["Правообладатель", "Подписка", "ППД", "Цена", "ЗАВ", "Предупреждения"],
    "Аудио и статистика": ["ТТС", "Чтецы", "Хронометраж", "Чтений", "Слушаний", "Отзывов", "Цитат"],
}
FIELDS = [f for g in FIELD_GROUPS.values() for f in g]          # «Издательство» включено всегда
BASIC = ["Автор", "Название", "Ссылка", "Тип книги", "Правообладатель", "Подписка", "ППД", "Цена"]


# ---------- логотип и страница ----------

def find_logo():
    for ext in ("png", "svg", "jpg", "jpeg", "webp"):
        p = ASSETS / f"logo.{ext}"
        if p.exists():
            return p
    return None


LOGO = find_logo()


def _square_icon(size):
    """Логотип -> квадратный PNG с прозрачными полями (иконка вкладки)."""
    from PIL import Image
    img = Image.open(LOGO).convert("RGBA")
    img.thumbnail((size, size))
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2), img)
    return canvas


def page_icon():
    if LOGO and LOGO.suffix != ".svg":
        try:
            return _square_icon(128)
        except Exception:
            pass
    return "📚"


def favicon_js():
    """Запасной путь: Streamlit Cloud может не подхватить page_icon — ставим иконку скриптом."""
    if not LOGO:
        return None
    try:
        if LOGO.suffix == ".svg":
            uri = "data:image/svg+xml;base64," + base64.b64encode(LOGO.read_bytes()).decode("ascii")
        else:
            buf = io.BytesIO()
            _square_icon(64).save(buf, format="PNG")
            uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None
    return ("<script>(function(){[window.parent,window.top].forEach(function(w){try{var d=w.document;"
            "var l=d.querySelector(\"link[rel*='icon']\");if(!l){l=d.createElement('link');l.rel='icon';d.head.appendChild(l);}"
            f"l.href='{uri}';}}catch(e){{}}}});}})();</script>")


st.set_page_config(page_title=f"{APP_NAME} — Яндекс Книги", page_icon=page_icon(),
                   layout="wide", initial_sidebar_state="collapsed")


def logo_html():
    if not LOGO:
        return '<span class="pt-logo-fallback">📚</span>'
    mime = {"png": "image/png", "svg": "image/svg+xml", "jpg": "image/jpeg",
            "jpeg": "image/jpeg", "webp": "image/webp"}[LOGO.suffix.lstrip(".")]
    b64 = base64.b64encode(LOGO.read_bytes()).decode("ascii")
    return f'<img class="pt-logo" src="data:{mime};base64,{b64}" alt="logo">'


# ---------- Supabase ----------

SB_URL = st.secrets["SUPABASE_URL"].rstrip("/")
SB_KEY = st.secrets["SUPABASE_SERVICE_KEY"]
HEAD = {"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}"}


def rest(method, path, params=None, payload=None, prefer=None):
    h = {**HEAD, "Content-Type": "application/json"}
    if prefer:
        h["Prefer"] = prefer
    last = None
    for _ in range(3):
        try:
            r = requests.request(method, f"{SB_URL}/rest/v1/{path}", params=params,
                                 json=payload, headers=h, timeout=30)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout) as e:
            last = e
    raise last


@st.cache_data(ttl=600, show_spinner=False)
def load_result(path):
    r = requests.get(f"{SB_URL}/storage/v1/object/{path}", headers=HEAD, timeout=120)
    if not r.ok:
        return None
    data = r.content
    return {"bytes": data,
            "books": pd.read_excel(io.BytesIO(data), sheet_name="Книги"),
            "nf": pd.read_excel(io.BytesIO(data), sheet_name="Не найдено")}


def parse_dt(s):
    s = (s or "").replace("Z", "+00:00")
    m = re.match(r"(.*?\.)(\d+)(.*)$", s)
    if m:
        s = m.group(1) + (m.group(2) + "000000")[:6] + m.group(3)
    return datetime.fromisoformat(s)


def fmt_msk(s):
    try:
        return parse_dt(s).astimezone(MSK).strftime("%d.%m.%Y %H:%M")
    except Exception:
        return s or ""


# ---------- cookies (сессия и тема переживают обновление страницы) ----------

def cookie(name):
    try:
        return st.context.cookies.get(name)
    except Exception:
        return None


def queue_cookie(name, value, days):
    st.session_state.setdefault("_cookies", []).append((name, value, days))


def flush_cookies():
    items = st.session_state.pop("_cookies", [])
    if not items:
        return
    js = "".join(
        f"parent.document.cookie='{n}={v}; max-age={int(d * 86400)}; path=/; SameSite=Lax; Secure';"
        for n, v, d in items)
    components.html(f"<script>try{{{js}}}catch(e){{}}</script>", height=0)


# ---------- пользователи и сессии ----------

def public_user(u):
    return {"id": u["id"], "username": u["username"], "display_name": u["display_name"], "role": u["role"]}


def users_exist():
    return bool(rest("GET", "app_users", params={"select": "id", "limit": "1"}).json())


def session_user(token):
    rows = rest("GET", "app_sessions", params={
        "select": "user_id,expires_at", "token_hash": f"eq.{token_hash(token)}"}).json()
    if not rows or parse_dt(rows[0]["expires_at"]) < datetime.now(timezone.utc):
        return None
    u = rest("GET", "app_users", params={"select": "*", "id": f"eq.{rows[0]['user_id']}",
                                         "active": "eq.true"}).json()
    return public_user(u[0]) if u else None


def start_session(user):
    token = new_token()
    exp = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat()
    rest("POST", "app_sessions", payload={"token_hash": token_hash(token), "user_id": user["id"],
                                          "expires_at": exp}, prefer="return=minimal")
    rest("PATCH", "app_users", params={"id": f"eq.{user['id']}"},
         payload={"last_login": datetime.now(timezone.utc).isoformat()}, prefer="return=minimal")
    st.session_state["user"], st.session_state["token"] = public_user(user), token
    queue_cookie(COOKIE_SESSION, token, SESSION_DAYS)
    st.query_params["s"] = token          # запасной путь: сессия переживает обновление, даже если cookie не сохранилась


def try_login(username, password):
    rows = rest("GET", "app_users", params={"select": "*", "username": f"eq.{username.strip().lower()}"}).json()
    if rows and rows[0]["active"] and verify_password(password, rows[0]["password_hash"]):
        return rows[0]
    return None


def logout():
    for tok in {st.session_state.get("token"), cookie(COOKIE_SESSION), st.query_params.get("s")} - {None, ""}:
        try:
            rest("DELETE", "app_sessions", params={"token_hash": f"eq.{token_hash(tok)}"})
        except Exception:
            pass
    queue_cookie(COOKIE_SESSION, "", 0)
    for k in ("user", "token", "job", "open_job"):
        st.session_state.pop(k, None)
    st.query_params.clear()


def current_user():
    if st.session_state.get("user"):
        return st.session_state["user"]
    for tok in (cookie(COOKIE_SESSION), st.query_params.get("s")):
        if tok:
            u = session_user(tok)
            if u:
                st.session_state["user"], st.session_state["token"] = u, tok
                if st.query_params.get("s") != tok:
                    st.query_params["s"] = tok
                return u
    return None


def login_screen():
    st.markdown(f'<div class="pt-header" style="justify-content:center;margin:40px 0 18px">{logo_html()}'
                f'<div><div class="pt-title">{APP_NAME}</div>'
                f'<div class="pt-sub">Данные по каталогу на Яндекс Книгах</div></div></div>',
                unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        with st.container(border=True):
            if not users_exist():                      # первичная настройка: создаём администратора
                st.markdown("#### Первый запуск")
                st.caption("Создайте учётную запись администратора. Код настройки — секрет APP_PASSWORD.")
                with st.form("setup"):
                    code = st.text_input("Код настройки", type="password")
                    login = st.text_input("Логин")
                    name = st.text_input("Имя для отображения")
                    pwd = st.text_input("Пароль (не короче 8 символов)", type="password")
                    if st.form_submit_button("Создать администратора", type="primary"):
                        if code != st.secrets["APP_PASSWORD"]:
                            st.error("Неверный код настройки.")
                        elif not login.strip() or not name.strip() or len(pwd) < 8:
                            st.error("Заполните все поля, пароль — от 8 символов.")
                        else:
                            u = rest("POST", "app_users", payload={
                                "username": login.strip().lower(), "display_name": name.strip(),
                                "password_hash": hash_password(pwd), "role": "admin"},
                                prefer="return=representation").json()[0]
                            start_session(u)
                            st.rerun()
                return
            st.markdown("#### Вход")
            with st.form("login"):
                login = st.text_input("Логин")
                pwd = st.text_input("Пароль", type="password")
                if st.form_submit_button("Войти", type="primary", use_container_width=True):
                    u = try_login(login, pwd)
                    if u:
                        start_session(u)
                        st.rerun()
                    st.error("Неверный логин или пароль.")
            st.caption("Учётные записи создаёт администратор.")


# ---------- воркер ----------

def worker_status():
    """(online|None, возраст в секундах, текст). Время считает сервер БД — часы компьютеров не важны."""
    try:
        rows = rest("POST", "rpc/worker_status", payload={}).json()
        if rows and rows[0].get("age_seconds") is not None:
            age = float(rows[0]["age_seconds"])
            return age < ONLINE_SECONDS, age, rows[0].get("info") or ""
        return False, None, ""
    except Exception:
        return None, None, ""


def worker_chip():
    online, age, info = worker_status()
    if online is None:
        return '<span class="pt-chip"><span class="pt-dot warn"></span>статус воркера неизвестен</span>'
    if online:
        txt = f"воркер онлайн" + (f" · {info}" if info else "")
        return f'<span class="pt-chip"><span class="pt-dot ok"></span>{txt}</span>'
    ago = "" if age is None else f" · был {int(age // 60)} мин назад" if age >= 60 else ""
    return f'<span class="pt-chip"><span class="pt-dot bad"></span>воркер не в сети{ago}</span>'


# ---------- шапка ----------

def pills_html():
    tip = "Недоступно: источник пока не подключён"
    return ('<div class="pt-pills"><span class="pt-pill active">Yandex.books</span>'
            f'<span class="pt-pill disabled" data-tip="{tip}">Litres</span>'
            f'<span class="pt-pill disabled" data-tip="{tip}">МТС.Строки</span></div>')


def render_header(user):
    c1, c2, c3, c4 = st.columns([2.2, 2.4, 4.0, 2.3], vertical_alignment="center")
    with c1:
        st.markdown(f'<div class="pt-header">{logo_html()}<div><div class="pt-title">{APP_NAME}</div>'
                    f'<div class="pt-sub">Яндекс Книги · каталог АСТ</div></div></div>',
                    unsafe_allow_html=True)
    with c2:
        st.markdown(pills_html(), unsafe_allow_html=True)
    with c3:
        st.markdown('<div class="pt-chips">' + worker_chip()
                    + f'<span class="pt-chip">👤 {st.session_state["user"]["display_name"]}</span></div>',
                    unsafe_allow_html=True)
    with c4:
        t, b = st.columns([1.2, 1])
        t.toggle("Светлая тема", key="theme_light")
        if b.button("Выйти", use_container_width=True):
            logout()
            st.rerun()


# ---------- ввод ----------

def parse_input(mode, text):
    items, seen = [], set()
    if mode == "asta":
        for m in ASTA_RE.finditer(text or ""):
            code = m.group(0).upper()
            if code not in seen:
                seen.add(code)
                items.append({"asta": code, "author": None, "title": None})
    else:
        for line in (text or "").splitlines():
            line = line.strip()
            if not line:
                continue
            m = ASTA_RE.search(line)
            asta = m.group(0).upper() if m else None
            parts = [p.strip() for p in re.split(r"[;\t]", ASTA_RE.sub("", line)) if p.strip(" ;\t")]
            author = parts[0] if len(parts) >= 2 else None
            title = parts[1] if len(parts) >= 2 else (parts[0] if parts else None)
            if (asta or title) and (asta, title) not in seen:
                seen.add((asta, title))
                items.append({"asta": asta, "author": author, "title": title})
    return items[:MAX_ROWS]


def create_job(user, items, fields, refresh):
    job = rest("POST", "jobs", payload={
        "owner": user["display_name"], "user_id": user["id"], "status": "queued",
        "total_items": len(items), "fields": {"columns": fields, "refresh": refresh},
    }, prefer="return=representation").json()[0]
    rows = [{"job_id": job["id"], "n": i + 1, "asta": it.get("asta"), "author": it.get("author"),
             "title": it.get("title"), "state": "known" if it.get("asta") else "pending"}
            for i, it in enumerate(items)]
    for i in range(0, len(rows), 200):
        rest("POST", "job_items", payload=rows[i:i + 200], prefer="return=minimal")
    return job["id"]


def set_fields(names):
    for f in FIELDS:
        st.session_state[f"fld_{f}"] = f in names


# ---------- задача: прогресс, результат ----------

def status_chip(status):
    return f'<span class="pt-status {status}">{STATUS_RU.get(status, status)}</span>'


def can_see(job, user):
    return user["role"] == "admin" or job.get("user_id") == user["id"] or (
        job.get("user_id") is None and job.get("owner") == user["display_name"])


def job_body(job_id, scope, user):
    """Рисует карточки «Прогресс» и «Вывод». Возвращает статус задачи."""
    rows = rest("GET", "jobs", params={"select": "*", "id": f"eq.{job_id}"}).json()
    if not rows:
        st.error("Задача не найдена.")
        return "missing"
    job = rows[0]
    if not can_see(job, user):
        st.error("Эта задача принадлежит другому пользователю.")
        return "forbidden"
    status = job["status"]

    with st.container(border=True):
        h1, h2 = st.columns([2, 1], vertical_alignment="center")
        h1.markdown(f"#### Прогресс &nbsp; {status_chip(status)}", unsafe_allow_html=True)
        if status == "queued":
            ahead = rest("GET", "jobs", params={
                "select": "id", "status": "in.(queued,running)", "created_at": f"lt.{job['created_at']}"},
                prefer="count=exact").headers.get("Content-Range", "0/0").split("/")[-1]
            h2.markdown(f"<div style='text-align:right'>№ в очереди: <b>{int(ahead) + 1}</b></div>",
                        unsafe_allow_html=True)
        pct = min(int(job.get("progress") or 0), 100)
        st.progress(pct / 100, text=f"{pct}% · создана {fmt_msk(job['created_at'])}"
                    + (f" · строк: {job['total_items']}" if job.get("total_items") else ""))
        if status == "queued" and worker_status()[0] is False:
            st.warning("Воркер сейчас не в сети — задача выполнится, как только он включится.")
        b1, b2, _ = st.columns([1, 1, 2])
        if status in ACTIVE and b1.button("Отменить", key=f"cancel_{scope}_{job_id}"):
            rest("PATCH", "jobs", params={"id": f"eq.{job_id}", "status": "in.(queued,running)"},
                 payload={"status": "cancelled"}, prefer="return=minimal")
            st.rerun()
        if status == "failed" and b1.button("Повторить", key=f"retry_{scope}_{job_id}"):
            rest("PATCH", "jobs", params={"id": f"eq.{job_id}"},
                 payload={"status": "queued", "error": None}, prefer="return=minimal")
            st.rerun()

    with st.container(border=True):
        o1, o2 = st.columns([2, 1], vertical_alignment="center")
        o1.markdown("#### Вывод")
        if status == "done" and job.get("result_path"):
            res = load_result(job["result_path"])
            if not res:
                st.error(f"Файл результата недоступен (хранится {RESULT_DAYS} дней).")
            else:
                o2.download_button("⬇ Скачать .xlsx", res["bytes"], file_name=f"ybooks_{job_id[:8]}.xlsx",
                                   key=f"dl_{scope}_{job_id}", type="primary", use_container_width=True)
                books = res["books"]
                st.caption(f"Найдено строк: {len(books)} (показаны первые 50). "
                           "ASTA подтягивается из базы — по ссылке или по точному совпадению названия.")
                st.markdown(html_table(books.head(50)), unsafe_allow_html=True)
                if len(res["nf"]):
                    st.warning(f"Не найдено / требует внимания: {len(res['nf'])}")
                    st.markdown(html_table(res["nf"]), unsafe_allow_html=True)
            needs_info_form(job, scope, user)
        elif status == "failed":
            st.error(f"Задача завершилась с ошибкой: {job.get('error')}")
        elif status == "cancelled":
            st.info("Задача отменена.")
        else:
            st.markdown('<div class="pt-empty"><div class="big">⏳</div>'
                        'Результаты появятся здесь после обработки. Страница обновляется сама.</div>',
                        unsafe_allow_html=True)
    return status


def needs_info_form(job, scope, user):
    """ASTA нет в базе — просим автора и название и ставим новую задачу (диалог из ТЗ, п. 7.2)."""
    items = rest("GET", "job_items", params={"select": "n,asta", "job_id": f"eq.{job['id']}",
                                             "state": "eq.needs_info", "order": "n.asc"}).json()
    if not items:
        return
    st.markdown("##### Для этих ASTA нет данных в базе")
    st.caption("Укажите автора и название — найденные книги будут добавлены в базу с пометкой «вручную».")
    df = pd.DataFrame([{"ASTA": i["asta"], "Автор": "", "Название": ""} for i in items])
    edited = st.data_editor(df, key=f"need_{scope}_{job['id']}", hide_index=True, num_rows="fixed",
                            disabled=["ASTA"], use_container_width=True)
    if st.button("Искать эти книги", key=f"needgo_{scope}_{job['id']}", type="primary"):
        def clean(v):
            return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()
        todo = [{"asta": r["ASTA"], "author": clean(r["Автор"]) or None, "title": clean(r["Название"])}
                for _, r in edited.iterrows() if clean(r["Название"])]
        if not todo:
            st.warning("Заполните название хотя бы у одной строки.")
        else:
            fields = job.get("fields") or {}
            new_id = create_job(user, todo, fields.get("columns") or FIELDS, bool(fields.get("refresh")))
            st.session_state["job"] = st.session_state["open_job"] = new_id
            st.query_params["job"] = new_id
            st.rerun()


@st.fragment(run_every=4)
def live_job(job_id, scope, user):
    """Панель задачи с автообновлением; по завершении перерисовывает страницу целиком."""
    if job_body(job_id, scope, user) not in ACTIVE:
        st.rerun()


def show_job(job_id, scope, user):
    rows = rest("GET", "jobs", params={"select": "status", "id": f"eq.{job_id}"}).json()
    if rows and rows[0]["status"] in ACTIVE:
        live_job(job_id, scope, user)
    else:
        job_body(job_id, scope, user)


# ---------- вкладки ----------

def params_card(user, bordered=True):
    """Параметры поиска: ввод слева, поля выгрузки справа."""
    with st.container(border=bordered):
        if bordered:
            st.markdown("#### Параметры поиска")
        mode = st.radio("Искать по", ["Коды ASTA", "Название + автор"], horizontal=True, key="mode_radio")
        mode_key = "asta" if mode == "Коды ASTA" else "title"
        cl, cr = st.columns([1, 1.25], gap="large")
        with cl:
            st.markdown('<div class="pt-step"><b>1</b><span>Список</span></div>', unsafe_allow_html=True)
            placeholder = ("ASTA00000000068977\nASTA00000000066626\n..." if mode_key == "asta"
                           else "Автор;Название\nАвтор;Название;ASTA00000000068977\nНазвание")
            text = st.text_area("Список", height=150, placeholder=placeholder, label_visibility="collapsed")
            up = st.file_uploader("…или файл CSV / XLSX", type=["csv", "txt", "xlsx"])
            if up is not None:
                if up.name.endswith(".xlsx"):
                    text = "\n".join(";".join("" if v is None else str(v) for v in row)
                                     for row in pd.read_excel(up, header=None).itertuples(index=False))
                else:
                    text = up.getvalue().decode("utf-8", errors="replace")
            refresh = st.checkbox("Принудительно обновить данные с сайта", value=False,
                                  help="По умолчанию данные из базы моложе 24 часов берутся без обращения к сайту. "
                                       "Отметьте, чтобы заново открыть каждую карточку (дольше).")
        with cr:
            st.markdown('<div class="pt-step"><b>2</b><span>Поля выгрузки</span></div>', unsafe_allow_html=True)
            p1, p2, p3 = st.columns(3)
            p1.button("Все", on_click=set_fields, args=(FIELDS,), use_container_width=True)
            p2.button("Основные", on_click=set_fields, args=(BASIC,), use_container_width=True)
            p3.button("Сбросить", on_click=set_fields, args=([],), use_container_width=True)
            st.checkbox("Издательство — всегда", value=True, disabled=True)
            groups = list(FIELD_GROUPS.items())
            g1, g2 = st.columns(2)
            for col, part in ((g1, groups[:2]), (g2, groups[2:])):
                with col:
                    for gname, names in part:
                        st.markdown(f'<div class="pt-group">{gname}</div>', unsafe_allow_html=True)
                        for f in names:
                            st.checkbox(f, key=f"fld_{f}")
        selected = [f for f in FIELDS if st.session_state.get(f"fld_{f}")]
        items = parse_input(mode_key, text)
        b1, b2 = st.columns([3, 1.3], vertical_alignment="center")
        b2.caption(f"Распознано строк: {len(items)} (максимум {MAX_ROWS})")
        if b1.button("🔎 Искать", type="primary", use_container_width=True, disabled=not items):
            new_id = create_job(user, items, selected, refresh)
            st.session_state["job"] = new_id
            st.query_params["job"] = new_id
            st.rerun()


def close_job():
    st.session_state.pop("job", None)
    if "job" in st.query_params:
        del st.query_params["job"]


def tab_search(user):
    job_id = st.session_state.get("job")
    if job_id:                                    # результат — на всю ширину, параметры свёрнуты
        h1, h2 = st.columns([6, 1.3], vertical_alignment="center")
        with h1.expander("⚙ Параметры поиска — изменить / новый поиск", expanded=False):
            params_card(user, bordered=False)
        if h2.button("✕ Закрыть результат", use_container_width=True):
            close_job()
            st.rerun()
        show_job(job_id, "s", user)
    else:
        left, right = st.columns([1.8, 1], gap="large")
        with left:
            params_card(user)
        with right:
            with st.container(border=True):
                st.markdown("#### Как это работает")
                st.markdown(
                    '<div class="pt-hint">1. Вставьте коды <b>ASTA</b> или пары «Автор;Название».<br>'
                    '2. Отметьте нужные поля.<br>3. Нажмите «Искать» — задача встанет в очередь, '
                    'а готовый Excel появится здесь и во вкладке «Мои задачи».</div>', unsafe_allow_html=True)
                st.markdown("")
                st.markdown(
                    "- **Поиск по названию** показывает все найденные издания (текст и аудио) с правообладателем АСТ.\n"
                    "- **ASTA** в таблице подтягивается из базы: по ссылке или по точному совпадению названия.\n"
                    "- Если кода ASTA нет в базе, после обработки появится форма: укажите автора и название.\n"
                    "- За один запрос — до 500 строк. Большие списки можно ставить на ночь.")


def tab_jobs(user):
    params = {"select": "id,status,progress,created_at,total_items,owner", "order": "created_at.desc",
              "limit": "40", "user_id": f"eq.{user['id']}"}
    jobs = rest("GET", "jobs", params=params).json()
    left, right = st.columns([1, 1.5], gap="large")
    with left:
        st.markdown("#### Мои задачи")
        if not jobs:
            st.markdown('<div class="pt-empty"><div class="big">🗂</div>Пока нет задач.</div>', unsafe_allow_html=True)
        for j in jobs:
            with st.container(border=True):
                a, b = st.columns([3, 1], vertical_alignment="center")
                a.markdown(f"**{fmt_msk(j['created_at'])}** &nbsp; {status_chip(j['status'])}<br>"
                           f"<span style='color:var(--muted);font-size:.82rem'>"
                           f"строк: {j.get('total_items') or '—'} · {int(j.get('progress') or 0)}%</span>",
                           unsafe_allow_html=True)
                if b.button("Открыть", key=f"open_{j['id']}", use_container_width=True):
                    st.session_state["open_job"] = j["id"]
                    st.rerun()
    with right:
        oj = st.session_state.get("open_job")
        if oj:
            show_job(oj, "j", user)
        else:
            st.markdown('<div class="pt-empty"><div class="big">👈</div>Выберите задачу слева.</div>',
                        unsafe_allow_html=True)


def spacer(px=18):
    st.markdown(f'<div style="height:{px}px"></div>', unsafe_allow_html=True)


def tab_admin(user):
    t_users, t_queue, t_db, t_service = st.tabs(["Пользователи", "Очередь и воркер", "База", "Обслуживание"])

    with t_users:
        users = rest("GET", "app_users", params={"select": "id,username,display_name,role,active,last_login",
                                                 "order": "id.asc"}).json()
        df = pd.DataFrame([{"Логин": u["username"], "Имя": u["display_name"], "Роль": u["role"],
                            "Активен": "да" if u["active"] else "нет",
                            "Последний вход": fmt_msk(u["last_login"]) if u["last_login"] else "—"}
                           for u in users])
        spacer(6)
        st.markdown(html_table(df), unsafe_allow_html=True)
        spacer(28)
        c1, c2 = st.columns(2, gap="large")
        with c1, st.container(border=True):
            st.markdown("##### Новый пользователь")
            with st.form("add_user", clear_on_submit=True, border=False):
                lg = st.text_input("Логин")
                nm = st.text_input("Имя для отображения")
                pw = st.text_input("Пароль (от 8 символов)", type="password")
                role = st.selectbox("Роль", ["user", "admin"])
                if st.form_submit_button("Создать", type="primary"):
                    if not lg.strip() or not nm.strip() or len(pw) < 8:
                        st.error("Заполните все поля, пароль — от 8 символов.")
                    elif any(u["username"] == lg.strip().lower() for u in users):
                        st.error("Такой логин уже есть.")
                    else:
                        rest("POST", "app_users", payload={
                            "username": lg.strip().lower(), "display_name": nm.strip(),
                            "password_hash": hash_password(pw), "role": role}, prefer="return=minimal")
                        st.success("Пользователь создан.")
                        st.rerun()
        with c2, st.container(border=True):
            st.markdown("##### Пароль и доступ")
            with st.form("edit_user", border=False):
                who = st.selectbox("Пользователь", [u["username"] for u in users])
                pw2 = st.text_input("Новый пароль (пусто — не менять)", type="password")
                act = st.radio("Доступ", ["не менять", "включить", "отключить"], horizontal=True)
                if st.form_submit_button("Применить"):
                    target = next(u for u in users if u["username"] == who)
                    patch, err = {}, None
                    if pw2:
                        if len(pw2) < 8:
                            err = "Пароль — от 8 символов."
                        else:
                            patch["password_hash"] = hash_password(pw2)
                    if not err and act != "не менять":
                        if target["id"] == user["id"] and act == "отключить":
                            err = "Нельзя отключить самого себя."
                        else:
                            patch["active"] = act == "включить"
                    if err:
                        st.error(err)
                    elif patch:
                        rest("PATCH", "app_users", params={"id": f"eq.{target['id']}"}, payload=patch,
                             prefer="return=minimal")
                        if "password_hash" in patch or patch.get("active") is False:
                            rest("DELETE", "app_sessions", params={"user_id": f"eq.{target['id']}"})
                        st.success("Готово.")
                        st.rerun()

    with t_queue:
        spacer(6)
        st.markdown(worker_chip(), unsafe_allow_html=True)
        spacer(14)
        jobs = rest("GET", "jobs", params={"select": "id,owner,status,progress,created_at,total_items",
                                           "status": "in.(queued,running)", "order": "created_at.asc"}).json()
        if not jobs:
            st.info("Очередь пуста.")
        for j in jobs:
            a, b = st.columns([4, 1], vertical_alignment="center")
            a.markdown(f"{status_chip(j['status'])} &nbsp; **{j['owner']}** · {fmt_msk(j['created_at'])} · "
                       f"строк: {j.get('total_items') or '—'} · {int(j.get('progress') or 0)}%",
                       unsafe_allow_html=True)
            if b.button("Отменить", key=f"adm_cancel_{j['id']}"):
                rest("PATCH", "jobs", params={"id": f"eq.{j['id']}"}, payload={"status": "cancelled"},
                     prefer="return=minimal")
                st.rerun()

    with t_db:
        spacer(6)
        try:
            stats = rest("POST", "rpc/db_stats", payload={}).json()
            df = pd.DataFrame(stats).rename(columns={"edition_type": "Тип", "availability": "Статус",
                                                     "total": "Всего", "with_uuid": "Со ссылкой"})
            st.markdown(html_table(df), unsafe_allow_html=True)
        except Exception as e:
            st.error(f"Сводка недоступна (выполнен ли app_patch.sql?): {e}")
        spacer(26)
        st.markdown("##### Книги на ручную проверку (последние 100)")
        rows = rest("GET", "books", params={
            "select": "asta,edition_type,title,search_note", "or": "(search_note.like.проверить*,search_note.like.вероятно*,"
                                                                  "search_note.like.точно*,search_note.like.несколько*)",
            "order": "search_checked_at.desc", "limit": "100"}).json()
        if rows:
            st.markdown(html_table(pd.DataFrame(rows).rename(columns={
                "asta": "ASTA", "edition_type": "Тип", "title": "Название", "search_note": "Пометка"}), max_cell=240),
                unsafe_allow_html=True)
        else:
            st.caption("Пока нет.")
        st.caption("Ежемесячная загрузка новой выгрузки Яндекса выполняется локально скриптом import_export.py.")

    with t_service:
        spacer(6)
        st.markdown("##### Диагностика сессии")
        st.caption(f"cookie сессии получена сервером: {'да' if cookie(COOKIE_SESSION) else 'нет'} · "
                   f"параметр входа в адресе: {'да' if st.query_params.get('s') else 'нет'}")
        spacer(22)
        st.markdown(f"##### Очистка файлов старше {RESULT_DAYS} дней")
        if st.button("Удалить старые результаты"):
            cutoff = (datetime.now(timezone.utc) - timedelta(days=RESULT_DAYS)).isoformat()
            old = rest("GET", "jobs", params={"select": "id,result_path", "status": "eq.done",
                                              "result_path": "not.is.null", "finished_at": f"lt.{cutoff}"}).json()
            n = 0
            for j in old:
                requests.delete(f"{SB_URL}/storage/v1/object/{j['result_path']}", headers=HEAD, timeout=30)
                rest("PATCH", "jobs", params={"id": f"eq.{j['id']}"}, payload={"result_path": None},
                     prefer="return=minimal")
                n += 1
            st.success(f"Удалено файлов: {n}")


# ---------- запуск ----------

def main():
    # тема: из cookie при первом заходе, дальше — переключатель в шапке
    if "theme_light" not in st.session_state:
        st.session_state["theme_light"] = cookie(COOKIE_THEME) == "light"
    theme = "light" if st.session_state["theme_light"] else "dark"
    st.markdown(build_css(theme), unsafe_allow_html=True)

    user = current_user()
    if not user:
        login_screen()
        flush_cookies()
        if not st.session_state.get("user"):
            st.stop()
        user = st.session_state["user"]

    render_header(user)
    theme = "light" if st.session_state["theme_light"] else "dark"
    if st.session_state.get("_theme_saved") != theme and cookie(COOKIE_THEME) != theme:
        queue_cookie(COOKIE_THEME, theme, 365)
    st.session_state["_theme_saved"] = theme
    st.markdown(build_css(theme), unsafe_allow_html=True)
    flush_cookies()

    if LOGO and not st.session_state.get("_fav"):
        js = favicon_js()
        if js:
            components.html(js, height=0)
        st.session_state["_fav"] = True

    # возврат к задаче по ссылке ?job=...
    qp_job = st.query_params.get("job")
    if qp_job and not st.session_state.get("job"):
        st.session_state["job"] = qp_job
    for f in FIELDS:
        st.session_state.setdefault(f"fld_{f}", True)

    tabs = ["🔎 Поиск", "🗂 Мои задачи"] + (["⚙ Админ"] if user["role"] == "admin" else [])
    objs = st.tabs(tabs)
    with objs[0]:
        tab_search(user)
    with objs[1]:
        tab_jobs(user)
    st.caption("Не пересылайте адрес страницы из адресной строки целиком — в нём может быть ваш вход.")
    if user["role"] == "admin":
        with objs[2]:
            tab_admin(user)


main()

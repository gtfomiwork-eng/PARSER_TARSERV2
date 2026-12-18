# -*- coding: utf-8 -*-
"""M3: интерфейс «Parser Tarser». Деплой: Streamlit Community Cloud.
Secrets (Settings -> Secrets): SUPABASE_URL, SUPABASE_SERVICE_KEY, APP_PASSWORD."""
import io
import re
import time
from datetime import datetime, timezone

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Parser Tarser — Яндекс Книги", page_icon="📚", layout="wide")

SB_URL = st.secrets["SUPABASE_URL"].rstrip("/")
SB_KEY = st.secrets["SUPABASE_SERVICE_KEY"]
HEAD = {"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}"}
ASTA_RE = re.compile(r"ASTA\d+", re.I)
MAX_ROWS = 500

FIELDS = ["Наличие пары", "Автор", "Название", "ТТС", "Ссылка", "Продающий текст",
          "Аннотация", "Теги", "Год выхода", "Правообладатель", "Кол-во страниц",
          "Чтецы", "Чтений", "Слушаний", "Отзывов", "Цитат", "Хронометраж",
          "Переводчики", "Цена", "Подписка", "ППД", "ЗАВ", "Предупреждения",
          "Серия", "Тип книги"]          # «Издательство» всегда включено (ТЗ п. 13)


# ---------- Supabase REST ----------

def rest(method, table, params=None, payload=None, prefer=None):
    h = {**HEAD, "Content-Type": "application/json"}
    if prefer:
        h["Prefer"] = prefer
    r = requests.request(method, f"{SB_URL}/rest/v1/{table}",
                         params=params, json=payload, headers=h, timeout=30)
    r.raise_for_status()
    return r


def storage_get(path):
    r = requests.get(f"{SB_URL}/storage/v1/object/{path}", headers=HEAD, timeout=120)
    return r.content if r.ok else None


# ---------- вход ----------

if not st.session_state.get("auth"):
     col1, col2 = st.columns([1, 12], vertical_alignment="center")
    with col1:
        st.image("piratesmall.jpg", width=36)  # укажите путь к вашему файлу
    with col2:
        st.markdown("## Parser Tarser")
    with st.form("login"):
        pwd = st.text_input("Пароль", type="password")
        name = st.text_input("Ваше имя (будет видно в очереди)")
        if st.form_submit_button("Войти", type="primary"):
            if pwd == st.secrets["APP_PASSWORD"] and name.strip():
                st.session_state["auth"], st.session_state["user"] = True, name.strip()
                st.rerun()
            st.error("Неверный пароль или не указано имя.")
    st.stop()

# ---------- шапка ----------

c1, c2, c3 = st.columns([2, 3, 1])
with c1:
    st.markdown("### 🟧 Parser Tarser")
with c2:
    st.radio("Источник", ["Yandex.books", "Litres (скоро)", "МТС.Строки (скоро)"],
             horizontal=True, label_visibility="collapsed", key="src")
    if st.session_state.src != "Yandex.books":
        st.warning("Этот источник пока не подключён.")
        st.stop()
with c3:
    st.caption(f"👤 {st.session_state['user']}")

st.markdown("## Поиск по каталогам")
left, right = st.columns([1.1, 1], gap="large")


# ---------- разбор ввода ----------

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


# ---------- левая карточка: параметры ----------

with left:
    with st.container(border=True):
        st.markdown("#### Параметры поиска")
        mode = st.radio("Поиск по:", ["Коды ASTA", "Название + автор"], horizontal=True)
        mode_key = "asta" if mode == "Коды ASTA" else "title"
        f1, f2 = st.columns(2)
        with f1:
            st.markdown("**1. Вставьте список:**")
            placeholder = ("ASTA00000000068977\nASTA00000000066626\n..." if mode_key == "asta"
                           else "Автор;Название\nили Автор;Название;ASTA...")
            text = st.text_area("Список", height=320, placeholder=placeholder,
                                label_visibility="collapsed")
            up = st.file_uploader("или файл CSV/XLSX", type=["csv", "txt", "xlsx"])
            if up is not None:
                if up.name.endswith(".xlsx"):
                    text = "\n".join(";".join("" if v is None else str(v) for v in row)
                                     for row in pd.read_excel(up, header=None).itertuples(index=False))
                else:
                    text = up.getvalue().decode("utf-8", errors="replace")
        with f2:
            st.markdown("**2. Выберите поля выгрузки:**")
            st.checkbox("Издательство (всегда включено)", value=True, disabled=True)
            box = st.container(height=260)
            selected = [f for f in FIELDS if box.checkbox(f, value=True, key=f"fld_{f}")]
            refresh = st.checkbox("Обновить с сайта (игнорировать снимки из БД)", value=False)

        items = parse_input(mode_key, text)
        st.caption(f"Распознано строк: {len(items)} (максимум {MAX_ROWS})")
        if st.button("Искать", type="primary", use_container_width=True,
                     disabled=not items):
            job = rest("POST", "jobs", payload={
                "owner": st.session_state["user"], "status": "queued",
                "fields": {"columns": selected, "refresh": refresh},
            }, prefer="return=representation").json()[0]
            rows = [{"job_id": job["id"], "n": i + 1, **it,
                     "state": "known" if it["asta"] else "pending"}
                    for i, it in enumerate(items)]
            for i in range(0, len(rows), 200):
                rest("POST", "job_items", payload=rows[i:i + 200], prefer="return=minimal")
            st.session_state["job"] = job["id"]
            st.query_params["job"] = job["id"]
            st.rerun()


# ---------- правая колонка: прогресс и вывод ----------

job_id = st.query_params.get("job") or st.session_state.get("job")

with right:
    # — статус воркера —
    ws = rest("GET", "worker_state", params={"select": "*", "id": "eq.1"}).json()
    online = False
    if ws and ws[0].get("heartbeat"):
        hb = datetime.fromisoformat(ws[0]["heartbeat"].replace("Z", "+00:00"))
        online = (datetime.now(timezone.utc) - hb).total_seconds() < 90
    st.caption(("🟢 Воркер онлайн" if online else "🔴 Воркер не в сети — задачи будут ждать его включения")
               + (f" · {ws[0].get('info') or ''}" if ws else ""))

    if not job_id:
        with st.container(border=True):
            st.markdown("#### Прогресс")
            st.progress(0, text="Задача ещё не отправлена")
        st.stop()

    job = rest("GET", "jobs", params={"select": "*", "id": f"eq.{job_id}"}).json()
    if not job:
        st.error("Задача не найдена."); st.stop()
    job = job[0]

    with st.container(border=True):
        h1, h2 = st.columns([2, 1])
        h1.markdown("#### Прогресс")
        if job["status"] == "queued":
            ahead = rest("GET", "jobs", params={
                "select": "id", "status": "in.(queued,running)",
                "created_at": f"lt.{job['created_at']}"},
                prefer="count=exact").headers.get("Content-Range", "0/0").split("/")[-1]
            h2.markdown(f"`№ в очереди: {int(ahead) + 1}`")
        st.progress(min(job.get("progress") or 0, 100) / 100,
                    text=f"{job.get('progress') or 0}% · статус: {job['status']}")
        st.caption(f"Ссылка для возврата к задаче: добавьте `?job={job_id}` к адресу страницы")

    with st.container(border=True):
        o1, o2 = st.columns([2, 1])
        o1.markdown("#### Вывод")
        if job["status"] == "done" and job.get("result_path"):
            data = storage_get(job["result_path"])
            if data:
                o2.download_button("Скачать в .xlsx", data,
                                   file_name=f"ybooks_{job_id[:8]}.xlsx", type="primary")
                df = pd.read_excel(io.BytesIO(data), sheet_name="Книги")
                st.dataframe(df.head(50), use_container_width=True, height=360)
                nf = pd.read_excel(io.BytesIO(data), sheet_name="Не найдено")
                if len(nf):
                    st.warning(f"Не найдено: {len(nf)}")
                    st.dataframe(nf, use_container_width=True)
            else:
                st.error("Файл результата недоступен (возможно, истёк срок хранения).")
        elif job["status"] == "failed":
            st.error(f"Задача завершилась с ошибкой: {job.get('error')}")
        else:
            st.caption("Результаты появятся в таблице после обработки.")
            time.sleep(5)
            st.rerun()      # автообновление, пока задача в работе

# -*- coding: utf-8 -*-
"""Оформление интерфейса: палитры, CSS, HTML-таблица. Тема переключается подстановкой переменных."""
import html

import pandas as pd

ACCENT = "#E8590C"

PALETTES = {
    "dark": {
        "bg": "#14171d", "card": "#1d222b", "card2": "#252b36", "input": "#161a21",
        "border": "#2f3745", "text": "#eceff4", "muted": "#9aa4b5", "accent": ACCENT,
        "accent_soft": "rgba(232,89,12,.16)", "ok": "#3fb950", "bad": "#f85149", "warn": "#d29922",
        "shadow": "0 4px 18px rgba(0,0,0,.35)",
    },
    "light": {
        "bg": "#f4f6f9", "card": "#ffffff", "card2": "#eef1f5", "input": "#ffffff",
        "border": "#dde2ea", "text": "#1c2430", "muted": "#667085", "accent": ACCENT,
        "accent_soft": "rgba(232,89,12,.10)", "ok": "#1a7f37", "bad": "#cf222e", "warn": "#9a6700",
        "shadow": "0 4px 16px rgba(20,30,50,.08)",
    },
}

def render_header(user):
    c1, c2, c3, c4 = st.columns([2.1, 2.3, 3.4, 1.6], vertical_alignment="center")
    ...
    with c3:
        st.markdown(f'<div class="pt-chips">{worker_chip()}'
                    f'<span class="pt-chip">👤 {user["display_name"]}</span></div>',
                    unsafe_allow_html=True)

def build_css(theme):
    p = PALETTES.get(theme, PALETTES["dark"])
    root = ";".join(f"--{k}:{v}" for k, v in p.items())
    return f"""
<style>
:root{{{root}}}
.stApp{{background:var(--bg);color:var(--text)}}
[data-testid="stHeader"]{{background:transparent}}
.block-container{padding:1rem 2rem 3rem;max-width:100%}
.stApp h1,.stApp h2,.stApp h3,.stApp h4,.stApp h5,.stApp p,.stApp label,.stApp li,
[data-testid="stMarkdownContainer"],[data-testid="stWidgetLabel"] p{{color:var(--text)}}
[data-testid="stCaptionContainer"],.stApp small{{color:var(--muted)!important}}
hr{{border-color:var(--border)}}

/* карточки (st.container(border=True)) */
[data-testid="stVerticalBlockBorderWrapper"]{{border-color:var(--border)!important;border-radius:16px!important;
  background:var(--card);box-shadow:var(--shadow)}}
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlockBorderWrapper"]{{box-shadow:none;background:transparent}}

/* поля ввода */
textarea,input,[data-baseweb="input"],[data-baseweb="textarea"],[data-baseweb="select"]>div{{
  background:var(--input)!important;color:var(--text)!important;border-color:var(--border)!important;border-radius:10px!important}}
textarea::placeholder,input::placeholder{{color:var(--muted)!important}}
[data-testid="stFileUploaderDropzone"]{{background:var(--input);border:1px dashed var(--border);border-radius:12px}}
[data-testid="stFileUploaderDropzone"] *{{color:var(--muted)!important}}

/* кнопки */
.stButton>button,.stDownloadButton>button{{border-radius:10px;border:1px solid var(--border);
  background:var(--card2);color:var(--text);font-weight:500;transition:all .15s}}
.stButton>button:hover,.stDownloadButton>button:hover{{border-color:var(--accent);color:var(--accent)}}
.stButton>button[kind="primary"],.stDownloadButton>button[kind="primary"],
.stFormSubmitButton>button[kind="primaryFormSubmit"]{{background:var(--accent);border-color:var(--accent);color:#fff}}
.stButton>button[kind="primary"]:hover,.stDownloadButton>button[kind="primary"]:hover{{filter:brightness(1.08);color:#fff}}
.stButton>button:disabled{{opacity:.45}}

/* вкладки */
[data-baseweb="tab-list"]{{gap:6px;border-bottom:1px solid var(--border)}}
[data-baseweb="tab"]{{border-radius:10px 10px 0 0;color:var(--muted)!important}}
[data-baseweb="tab"][aria-selected="true"]{{color:var(--accent)!important}}
[data-baseweb="tab-highlight"]{{background:var(--accent)!important}}
[data-baseweb="tab-panel"]{padding-top:1.2rem}
[data-baseweb="tab-panel"] [data-testid="stVerticalBlockBorderWrapper"]{margin-bottom:18px}

/* прогресс, уведомления */
[data-testid="stProgress"]>div>div>div>div{{background:var(--accent)}}
[data-testid="stAlert"]{{border-radius:12px}}

/* шапка */
.pt-header{{display:flex;align-items:center;gap:14px}}
.pt-logo{{height:44px;width:auto;border-radius:10px}}
.pt-logo-fallback{{font-size:34px;line-height:1}}
.pt-title{{font-size:1.45rem;font-weight:700;letter-spacing:.2px;line-height:1.1;color:var(--text)}}
.pt-sub{{font-size:.82rem;color:var(--muted)}}
.pt-pills{{display:flex;gap:8px;flex-wrap:wrap;justify-content:center}}
.pt-pill{{position:relative;padding:7px 16px;border-radius:999px;border:1px solid var(--border);
  background:var(--card);color:var(--text);font-size:.88rem;font-weight:500;user-select:none}}
.pt-pill.active{{background:var(--accent);border-color:var(--accent);color:#fff}}
.pt-pill.disabled{{opacity:.55;cursor:not-allowed}}
.pt-pill.disabled:hover::after{{content:attr(data-tip);position:absolute;left:50%;top:calc(100% + 8px);
  transform:translateX(-50%);white-space:nowrap;background:var(--text);color:var(--bg);padding:6px 10px;
  border-radius:8px;font-size:.78rem;z-index:50;box-shadow:var(--shadow)}}
.pt-chip{{display:inline-flex;align-items:center;gap:7px;padding:6px 12px;border-radius:999px;
  background:var(--card);border:1px solid var(--border);font-size:.82rem;color:var(--text)}}
.pt-dot{{width:9px;height:9px;border-radius:50%;display:inline-block}}
.pt-dot.ok{{background:var(--ok);box-shadow:0 0 0 3px rgba(63,185,80,.2)}}
.pt-dot.bad{{background:var(--bad)}}
.pt-dot.warn{{background:var(--warn)}}
.pt-chips{display:flex;gap:8px;justify-content:flex-end;flex-wrap:nowrap;white-space:nowrap;align-items:center}
.pt-chip{flex-shrink:0}

/* блоки контента */
.pt-step{{display:flex;align-items:center;gap:10px;margin:2px 0 8px}}
.pt-step b{{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:50%;
  background:var(--accent);color:#fff;font-size:.85rem}}
.pt-step span{{font-weight:600;color:var(--text)}}
.pt-group{{font-size:.74rem;text-transform:uppercase;letter-spacing:.8px;color:var(--muted);margin:10px 0 2px}}
.pt-hint{{background:var(--accent_soft);border:1px solid var(--accent);border-radius:12px;padding:12px 14px;
  font-size:.9rem;color:var(--text)}}
.pt-status{{display:inline-block;padding:3px 10px;border-radius:999px;font-size:.78rem;font-weight:600}}
.pt-status.queued{{background:rgba(210,153,34,.18);color:var(--warn)}}
.pt-status.running{{background:var(--accent_soft);color:var(--accent)}}
.pt-status.done{{background:rgba(63,185,80,.16);color:var(--ok)}}
.pt-status.failed,.pt-status.cancelled{{background:rgba(248,81,73,.16);color:var(--bad)}}
.pt-empty{{text-align:center;padding:28px 10px;color:var(--muted)}}
.pt-empty .big{{font-size:2.2rem}}


/* таблица результата */
.pt-table-wrap{{overflow:auto;max-height:430px;border:1px solid var(--border);border-radius:12px}}
.pt-table{{border-collapse:collapse;width:100%;font-size:.82rem}}
.pt-table th{{position:sticky;top:0;background:var(--card2);color:var(--muted);text-align:left;padding:8px 10px;
  font-weight:600;white-space:nowrap;border-bottom:1px solid var(--border)}}
.pt-table td{{padding:7px 10px;border-bottom:1px solid var(--border);color:var(--text);vertical-align:top;max-width:340px}}
.pt-table tr:hover td{{background:var(--accent_soft)}}
.pt-table a{{color:var(--accent);text-decoration:none}}
</style>
"""


def html_table(df, max_cell=160, link_cols=("Ссылка",)):
    """Безопасная HTML-таблица (экранирование значений; ссылки — только на books.yandex.ru)."""
    if df is None or df.empty:
        return ""
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = []
    for _, row in df.iterrows():
        tds = []
        for c in df.columns:
            v = row[c]
            s = "" if pd.isna(v) else str(v)
            if c in link_cols and s.startswith("https://books.yandex.ru/"):
                tds.append(f'<td><a href="{html.escape(s, quote=True)}" target="_blank" rel="noopener">открыть</a></td>')
                continue
            if len(s) > max_cell:
                s = s[:max_cell - 1] + "…"
            tds.append(f"<td>{html.escape(s)}</td>")
        body.append("<tr>" + "".join(tds) + "</tr>")
    return (f'<div class="pt-table-wrap"><table class="pt-table"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')

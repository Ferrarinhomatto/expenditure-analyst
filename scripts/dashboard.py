#!/usr/bin/env python3
"""dashboard.py — Dashboard locale del tracker spese (Streamlit).

SOLA LETTURA su spese.db: la dashboard non modifica mai i dati.
Avvio:
    /opt/anaconda3/bin/python3 -m streamlit run scripts/dashboard.py
poi si apre da sola nel browser su http://localhost:8501
"""
import os
import sqlite3

import pandas as pd
import plotly.express as px
import streamlit as st
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "spese.db")
CATEGORIES_PATH = os.path.join(ROOT, "categories.yaml")
REIMB_PATH = os.path.join(ROOT, "vault", "reimbursements.yaml")

st.set_page_config(page_title="Spese — dashboard", page_icon="💶", layout="wide")


@st.cache_data(ttl=60)
def load_data():
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("SELECT * FROM transactions", con)
    con.close()
    with open(CATEGORIES_PATH) as f:
        cats = yaml.safe_load(f)["categories"]
    with open(REIMB_PATH) as f:
        reimb_cfg = yaml.safe_load(f)
    df["month"] = df["data_registrazione"].str[:7]
    df["cluster"] = df["category"].map(lambda c: cats.get(c, {}).get("cluster", "Other"))
    df["spending"] = df["category"].map(lambda c: cats.get(c, {}).get("spending", True))
    return df, cats, reimb_cfg


def eur(x):
    s = f"{x:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{s} €"


df, cats, reimb_cfg = load_data()
sp_all = df[df["spending"]]  # categorie di spesa (totali NETTI: include i rimborsi positivi)

# ---------- Sidebar ----------
months = sorted(df["month"].unique(), reverse=True)
st.sidebar.title("💶 Spese")
sel = st.sidebar.selectbox("Mese", ["Tutto il periodo"] + months)
hide_exc = st.sidebar.checkbox("Escludi spese straordinarie (exceptional)", value=False)
st.sidebar.caption(f"DB: {len(df)} transazioni · "
                   f"{df['data_registrazione'].min()} → {df['data_registrazione'].max()}")

sp = sp_all if sel == "Tutto il periodo" else sp_all[sp_all["month"] == sel]
if hide_exc:
    sp = sp[sp["exceptional"] == 0]

# ---------- KPI ----------
st.title("Dashboard spese" + ("" if sel == "Tutto il periodo" else f" — {sel}"))

spent = -sp["amount"].sum()
k1, k2, k3, k4 = st.columns(4)
k1.metric("Spesa netta" + (" del mese" if sel != "Tutto il periodo" else " totale"), eur(spent))

if sel != "Tutto il periodo" and sel in months:
    i = months.index(sel)
    if i + 1 < len(months):
        prev = months[i + 1]
        prev_spent = -sp_all[sp_all["month"] == prev]["amount"].sum()
        k2.metric(f"Mese precedente ({prev})", eur(prev_spent), delta=eur(spent - prev_spent),
                  delta_color="inverse")

# Saldo genitori (sempre cumulato, indipendente dal filtro mese)
start = str(reimb_cfg["start_date"])
r_from = str(reimb_cfg["reimbursements_from"])
anticipato = -df[(df["reimbursable"] == 1) & (df["data_registrazione"] >= start)]["amount"].sum()
rimborsato = df[(df["category"] == "Reimbursements") & (df["data_registrazione"] >= r_from)]["amount"].sum()
saldo = (reimb_cfg.get("opening_balance") or 0) + anticipato - rimborsato
k3.metric("Saldo genitori (mi devono)", eur(saldo),
          help="Spese rimborsabili nette dal "
               f"{start} meno rimborsi ricevuti. Escluso il viaggio con Pedro (in attesa).")

aperti = df[df["note"].fillna("").str.match(r"^[A-Z]+ \|")]
k4.metric("Conti aperti con persone", eur(-aperti["amount"].sum()),
          help="Spese anticipate per altri (tag 'NOME | ...' nelle note).")

st.divider()

# ---------- Grafici ----------
c1, c2 = st.columns([3, 2])

with c1:
    st.subheader("Spesa netta per mese")
    monthly = sp_all if not hide_exc else sp_all[sp_all["exceptional"] == 0]
    m = monthly.groupby("month")["amount"].sum().mul(-1).reset_index(name="spesa")
    fig = px.bar(m, x="month", y="spesa", labels={"month": "", "spesa": "€"})
    fig.update_layout(margin=dict(t=10, b=10), height=320)
    st.plotly_chart(fig, width='stretch')

with c2:
    st.subheader("Per cluster")
    cl = sp.groupby("cluster")["amount"].sum().mul(-1).reset_index(name="spesa")
    cl = cl[cl["spesa"] > 0]
    fig = px.pie(cl, names="cluster", values="spesa", hole=0.45)
    fig.update_layout(margin=dict(t=10, b=10), height=320)
    st.plotly_chart(fig, width='stretch')

c3, c4 = st.columns([3, 2])

with c3:
    st.subheader("Per categoria")
    g = sp.groupby("category")["amount"].agg(n="size", spesa="sum")
    g["spesa"] *= -1
    g = g.sort_values("spesa", ascending=True).reset_index()
    fig = px.bar(g, y="category", x="spesa", orientation="h", text="n",
                 labels={"category": "", "spesa": "€", "n": "transazioni"})
    fig.update_layout(margin=dict(t=10, b=10), height=max(320, 24 * len(g)))
    st.plotly_chart(fig, width='stretch')

with c4:
    st.subheader("Top spese singole")
    top = sp[sp["amount"] < 0].nsmallest(12, "amount")[
        ["data_registrazione", "merchant", "amount", "category"]].copy()
    top["amount"] = top["amount"].mul(-1).map(eur)
    top.columns = ["Data", "Esercente", "Importo", "Categoria"]
    st.dataframe(top, hide_index=True, width='stretch')

# ---------- Conti aperti / sospesi ----------
with st.expander(f"Conti aperti con altre persone ({len(aperti)})"):
    if len(aperti):
        a = aperti[["data_registrazione", "merchant", "amount", "note"]].copy()
        a["amount"] = a["amount"].mul(-1).map(eur)
        a.columns = ["Data", "Esercente", "Anticipato", "Nota"]
        st.dataframe(a, hide_index=True, width='stretch')

pend = df[(df["category"] == "Uncategorized") | (df["reimbursable"].isna())]
with st.expander(f"Decisioni in sospeso ({len(pend)})"):
    if len(pend):
        p = pend[["data_registrazione", "merchant", "amount", "category"]].copy()
        p["amount"] = p["amount"].map(lambda v: eur(v))
        p.columns = ["Data", "Esercente", "Importo", "Categoria"]
        st.dataframe(p, hide_index=True, width='stretch')
        st.caption("Si risolvono in sessione con la skill /spese, non da qui (dashboard in sola lettura).")

# ---------- Transazioni ----------
st.divider()
st.subheader("Transazioni")
f1, f2 = st.columns([1, 2])
cat_sel = f1.multiselect("Categoria", sorted(df["category"].unique()))
search = f2.text_input("Cerca esercente")

t = df if sel == "Tutto il periodo" else df[df["month"] == sel]
if cat_sel:
    t = t[t["category"].isin(cat_sel)]
if search:
    t = t[t["merchant"].fillna("").str.contains(search, case=False)]
t = t.sort_values("data_registrazione", ascending=False)[
    ["data_registrazione", "merchant", "city", "amount", "category", "reimbursable", "note"]]
st.caption(f"{len(t)} transazioni · totale {eur(t['amount'].sum())}")
st.dataframe(t, hide_index=True, width='stretch', height=420)

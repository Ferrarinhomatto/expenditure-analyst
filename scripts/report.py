#!/usr/bin/env python3
"""report.py — Genera il report mensile come nota Obsidian in vault/reports/.

Legge spese.db (mai lo modifica), categories.yaml (cluster + flag spending) e
vault/reimbursements.yaml (config saldo genitori).

Contenuto della nota:
  - spesa totale del mese (solo categorie spending:true), con/senza straordinari
  - tabella per categoria (n, totale, confronto col mese precedente)
  - totali per cluster
  - top spese singole del mese
  - flussi non-spesa (Income / Transfers / Investments / Reimbursements)
  - saldo genitori cumulato a fine mese
  - decisioni in sospeso (Uncategorized, Cash da decidere)

Uso:
    python3 report.py             # ultimo mese completo presente nel DB
    python3 report.py 2025-12     # mese specifico
"""
import argparse
import os
import sqlite3
import sys

import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "spese.db")
CATEGORIES_PATH = os.path.join(ROOT, "categories.yaml")
REIMB_PATH = os.path.join(ROOT, "vault", "reimbursements.yaml")
REPORTS_DIR = os.path.join(ROOT, "vault", "reports")


def load_yaml(path):
    with open(path) as f:
        return yaml.safe_load(f)


def month_df(con, month):
    return pd.read_sql_query(
        "SELECT * FROM transactions WHERE substr(data_registrazione, 1, 7) = ?", con, params=(month,))


def prev_month(month):
    y, m = int(month[:4]), int(month[5:7])
    y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return f"{y:04d}-{m:02d}"


def eur(x):
    """Formato italiano: -1234.5 -> '-1.234,50 €'."""
    s = f"{x:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{s} €"


def parents_balance(con, cfg, through_month):
    """Saldo cumulato a fine mese: (spese rimborsabili, rimborsi, saldo, opening note)."""
    end = f"{through_month}-31"
    start = str(cfg["start_date"])
    r_from = str(cfg["reimbursements_from"])
    # Netto: include anche i rimborsi diretti accreditati nella stessa categoria
    # (es. +150 Transport 'volo Croazia'), che riducono l'anticipato.
    spent = con.execute(
        "SELECT COALESCE(SUM(-amount), 0) FROM transactions "
        "WHERE reimbursable=1 AND data_registrazione >= ? AND data_registrazione <= ?",
        (start, end)).fetchone()[0]
    received = con.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions "
        "WHERE category='Reimbursements' AND data_registrazione >= ? AND data_registrazione <= ?",
        (r_from, end)).fetchone()[0]
    opening = cfg.get("opening_balance")
    saldo = (opening or 0) + spent - received
    return spent, received, saldo, opening


def build_report(month, db_path=DB_PATH):
    con = sqlite3.connect(db_path)
    cats = load_yaml(CATEGORIES_PATH)["categories"]
    reimb_cfg = load_yaml(REIMB_PATH)
    spending_cats = {c for c, v in cats.items() if v.get("spending", True)}

    df = month_df(con, month)
    if df.empty:
        print(f"Nessuna transazione per {month} nel DB.")
        return None
    dfp = month_df(con, prev_month(month))

    # Tutte le righe delle categorie di spesa, incluse quelle POSITIVE (rimborsi
    # diretti accreditati nella stessa categoria): i totali sono NETTI.
    sp = df[df["category"].isin(spending_cats)]
    spp = dfp[dfp["category"].isin(spending_cats)]
    tot = -sp["amount"].sum()
    tot_ord = -sp[sp["exceptional"] == 0]["amount"].sum()

    lines = [f"# Report spese — {month}", ""]
    lines.append(f"**Spesa totale: {eur(tot)}**" +
                 (f" (ordinaria: {eur(tot_ord)}, straordinari: {eur(tot - tot_ord)})"
                  if tot != tot_ord else ""))
    if len(spp):
        d = tot - (-spp["amount"].sum())
        lines.append(f"Mese precedente ({prev_month(month)}): {eur(-spp['amount'].sum())} "
                     f"({'+' if d >= 0 else ''}{eur(d).replace(' €', '')} €)")
    lines.append("")

    # --- Per categoria ---
    lines += ["## Per categoria", "", "| Categoria | n | Totale | Mese prec. |", "|---|--:|--:|--:|"]
    g = sp.groupby("category")["amount"].agg(n="size", tot="sum").sort_values("tot")
    gp = spp.groupby("category")["amount"].sum() if len(spp) else pd.Series(dtype=float)
    for cat, row in g.iterrows():
        prev = eur(-gp[cat]) if cat in gp.index else "—"
        lines.append(f"| {cat} | {int(row['n'])} | {eur(-row['tot'])} | {prev} |")
    lines.append("")

    # --- Per cluster ---
    lines += ["## Per cluster", ""]
    sp_cl = sp.copy()
    sp_cl["cluster"] = sp_cl["category"].map(lambda c: cats.get(c, {}).get("cluster", "Other"))
    for cl, v in sp_cl.groupby("cluster")["amount"].sum().sort_values().items():
        pct = 100 * (-v) / tot if tot else 0
        lines.append(f"- **{cl}**: {eur(-v)} ({pct:.0f}%)")
    lines.append("")

    # --- Top spese ---
    lines += ["## Top 10 spese singole", ""]
    for _, r in sp.nsmallest(10, "amount").iterrows():
        flag = " ⚠️" if r["exceptional"] else ""
        lines.append(f"- {r['data_registrazione']} · {r['merchant']} · {eur(-r['amount'])} ({r['category']}){flag}")
    lines.append("")

    # --- Flussi non-spesa ---
    nsp = df[~df["category"].isin(spending_cats)]
    if len(nsp):
        lines += ["## Flussi non-spesa (esclusi dai totali)", ""]
        for cat, v in nsp.groupby("category")["amount"].sum().items():
            lines.append(f"- {cat}: {eur(v)}")
        lines.append("")

    # --- Saldo genitori ---
    spent, received, saldo, opening = parents_balance(con, reimb_cfg, month)
    lines += ["## Saldo genitori (cumulato a fine mese)", ""]
    lines.append(f"- Spese rimborsabili anticipate dal {reimb_cfg['start_date']}: {eur(spent)}")
    lines.append(f"- Rimborsi ricevuti (dopo l'azzeramento): {eur(received)}")
    if opening is None:
        lines.append("- Saldo apertura (viaggio Barcellona–Parigi, conti con Pedro): **in attesa**")
        lines.append(f"- **Saldo: {eur(saldo)} + viaggio Pedro** (mi devono)")
    else:
        lines.append(f"- Saldo apertura (viaggio Barcellona–Parigi): {eur(opening)}")
        lines.append(f"- **Saldo: {eur(saldo)}** (mi devono)")
    lines.append("")

    # --- Conti aperti con altre persone (note 'NOME | ...') ---
    tagged = pd.read_sql_query(
        "SELECT note, data_registrazione, merchant, amount FROM transactions "
        "WHERE note LIKE '%|%' AND note NOT LIKE 'Quota%' ORDER BY note, data_registrazione", con)
    tagged = tagged[tagged["note"].str.match(r"^[A-Z]+ \|")]
    if len(tagged):
        lines += ["## Conti aperti con altre persone", ""]
        tagged["person"] = tagged["note"].str.split("|").str[0].str.strip()
        for person, grp in tagged.groupby("person"):
            lines.append(f"**{person.title()}** — anticipato {eur(-grp['amount'].sum())}:")
            for _, r in grp.iterrows():
                lines.append(f"- {r['data_registrazione']} · {r['merchant']} · {eur(-r['amount'])}")
            lines.append("")

    # --- Decisioni in sospeso (su tutto il DB, non solo il mese) ---
    unk = pd.read_sql_query(
        "SELECT data_registrazione, merchant, amount FROM transactions "
        "WHERE category='Uncategorized' OR reimbursable IS NULL ORDER BY data_registrazione", con)
    if len(unk):
        lines += ["## Decisioni in sospeso", ""]
        for _, r in unk.iterrows():
            lines.append(f"- {r['data_registrazione']} · {r['merchant']} · {eur(r['amount'])}")
        lines.append("")

    con.close()

    os.makedirs(REPORTS_DIR, exist_ok=True)
    out = os.path.join(REPORTS_DIR, f"{month}.md")
    with open(out, "w") as f:
        f.write("\n".join(lines))
    print(f"Report scritto: {out}")
    return out


def latest_full_month(db_path=DB_PATH):
    """Ultimo mese completo = mese precedente alla data massima nel DB."""
    con = sqlite3.connect(db_path)
    hi = con.execute("SELECT MAX(data_registrazione) FROM transactions").fetchone()[0]
    con.close()
    if hi is None:
        raise SystemExit("DB vuoto: fare prima un ingest.")
    return prev_month(hi[:7])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("month", nargs="?", help="YYYY-MM (default: ultimo mese completo)")
    a = ap.parse_args()
    build_report(a.month or latest_full_month())


if __name__ == "__main__":
    sys.exit(main())

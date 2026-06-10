#!/usr/bin/env python3
"""ledger.py — Accumulo storico: ingest di un export Unicredit in spese.db.

Pipeline: parse_unicredit -> categorize -> dedup -> insert -> export.

Dedup: gli estratti si sovrappongono (lo stesso movimento appare in più file).
L'impronta dedup_hash è sha1(data_registrazione | importo | descrizione_normalizzata
| indice_occorrenza). L'indice di occorrenza distingue i duplicati LEGITTIMI
(es. due caffè identici lo stesso giorno): all'interno di un file, la prima
occorrenza di una tripla (data, importo, descrizione) ha indice 0, la seconda 1, ecc.
Lo stesso movimento produce la stessa impronta in qualunque file compaia.

Rimborsabilità: ereditata dalla categoria (categories.yaml).
  true -> 1, assente/false -> 0, 'ask' (caso Cash) -> NULL = decisione in sospeso.
I sospesi vengono elencati a fine ingest, insieme agli Uncategorized e ai
bonifici 048 grossi (Income vero o Reimbursement? va deciso a mano).

Uso:
    python3 ledger.py ingest <file.xls>     # importa (idempotente: rilanciarlo non duplica)
    python3 ledger.py status                # riepilogo del DB
"""
import argparse
import hashlib
import os
import re
import shutil
import sqlite3
import sys
from datetime import datetime, timezone

import pandas as pd
import yaml

sys.path.insert(0, os.path.dirname(__file__))
from parse_unicredit import parse_file
from categorize import categorize_df, normalize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "spese.db")
CATEGORIES_PATH = os.path.join(ROOT, "categories.yaml")
EXPORTS_DIR = os.path.join(ROOT, "exports")
RAW_DIR = os.path.join(ROOT, "raw")

# Regola utente (2026-06-10): l'unico bonifico in entrata "atteso" è il mensile di
# questo importo; qualunque altro va chiesto all'utente (Income/Reimbursement/altro).
EXPECTED_MONTHLY = 450.0


def load_categories(path=CATEGORIES_PATH):
    with open(path) as f:
        return yaml.safe_load(f)["categories"]


def reimbursable_from_category(category, categories):
    """1 / 0 / None (None = 'ask', decisione manuale in sospeso)."""
    flag = categories.get(category, {}).get("reimbursable", False)
    if flag is True:
        return 1
    if flag == "ask":
        return None
    return 0


def compute_dedup_hashes(df):
    """Aggiunge la colonna dedup_hash (vedi docstring del modulo)."""
    def norm_desc(d):
        return re.sub(r"\s+", " ", str(d)).strip().upper()

    keys = df.apply(lambda r: f"{r['data_registrazione']}|{r['amount']:.2f}|{norm_desc(r['description_raw'])}", axis=1)
    occ = keys.groupby(keys).cumcount()
    df = df.copy()
    df["dedup_hash"] = [hashlib.sha1(f"{k}|{i}".encode()).hexdigest() for k, i in zip(keys, occ)]
    return df


def ingest(path, db_path=DB_PATH):
    df = categorize_df(parse_file(path))
    df = compute_dedup_hashes(df)

    categories = load_categories()
    df["reimbursable"] = df["category"].map(lambda c: reimbursable_from_category(c, categories))
    df["exceptional"] = df["exceptional"].astype(int)

    source_file = os.path.basename(path)
    import_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    con = sqlite3.connect(db_path)
    inserted = 0
    for _, r in df.iterrows():
        cur = con.execute(
            """INSERT OR IGNORE INTO transactions
               (data_registrazione, data_valuta, causale, merchant, city, amount,
                category, exceptional, reimbursable, note, description_raw,
                source_file, import_date, dedup_hash)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (r["data_registrazione"], r["data_valuta"], r["causale"], r["merchant"],
             r["city"], r["amount"], r["category"], r["exceptional"],
             r["reimbursable"] if pd.notna(r["reimbursable"]) else None, None,
             r["description_raw"], source_file, import_date, r["dedup_hash"]),
        )
        inserted += cur.rowcount
    con.commit()

    # Archivia una copia del grezzo in raw/ (mai modificato, solo copiato).
    os.makedirs(RAW_DIR, exist_ok=True)
    raw_copy = os.path.join(RAW_DIR, source_file)
    if os.path.abspath(path) != os.path.abspath(raw_copy) and not os.path.exists(raw_copy):
        shutil.copy2(path, raw_copy)

    export(con)

    # --- Riepilogo ---
    skipped = len(df) - inserted
    print(f"File: {source_file}")
    print(f"Periodo: {df['data_registrazione'].min()} -> {df['data_registrazione'].max()}")
    print(f"Transazioni nel file: {len(df)} | NUOVE inserite: {inserted} | già presenti (saltate): {skipped}")

    # Decisioni in sospeso, lette dal DB (così restano visibili anche ai re-ingest).
    _print_pending(con)
    con.close()


def _print_pending(con):
    unk = pd.read_sql_query(
        "SELECT data_registrazione AS data, merchant, amount FROM transactions "
        "WHERE category='Uncategorized' ORDER BY data_registrazione", con)
    if len(unk):
        print(f"\n### Da categorizzare ({len(unk)}):")
        print(unk.to_string(index=False))

    ask = pd.read_sql_query(
        "SELECT id, data_registrazione AS data, merchant, amount FROM transactions "
        "WHERE reimbursable IS NULL ORDER BY data_registrazione", con)
    if len(ask):
        print(f"\n### Rimborsabile? Da decidere a mano ({len(ask)}):")
        print(ask.to_string(index=False))

    # Bonifici in entrata diversi dal mensile 450€ e non ancora chiariti (note vuota).
    big = pd.read_sql_query(
        "SELECT id, data_registrazione AS data, amount, category, substr(description_raw, 1, 110) AS descr "
        f"FROM transactions WHERE causale='048' AND amount != {EXPECTED_MONTHLY} "
        "AND note IS NULL ORDER BY data_registrazione", con)
    if len(big):
        print(f"\n### Bonifici in entrata != {EXPECTED_MONTHLY:.0f}€ — da chiedere all'utente ({len(big)}):")
        print(big.to_string(index=False))


def export(con):
    """Rigenera gli export di consultazione (xlsx + csv) dall'intero DB."""
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    df = pd.read_sql_query(
        "SELECT data_registrazione, data_valuta, causale, merchant, city, amount, "
        "category, exceptional, reimbursable, note, source_file "
        "FROM transactions ORDER BY data_registrazione DESC, id DESC", con)
    df.to_csv(os.path.join(EXPORTS_DIR, "spese.csv"), index=False)
    df.to_excel(os.path.join(EXPORTS_DIR, "spese.xlsx"), index=False)


def status(db_path=DB_PATH):
    con = sqlite3.connect(db_path)
    n, lo, hi = con.execute(
        "SELECT COUNT(*), MIN(data_registrazione), MAX(data_registrazione) FROM transactions").fetchone()
    print(f"Transazioni in spese.db: {n}" + (f" | periodo {lo} -> {hi}" if n else ""))
    if n:
        print("\nPer file di origine:")
        for f, c in con.execute("SELECT source_file, COUNT(*) FROM transactions GROUP BY source_file"):
            print(f"  {f}: {c}")
        _print_pending(con)
    con.close()


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_ing = sub.add_parser("ingest")
    p_ing.add_argument("file")
    sub.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "ingest":
        ingest(a.file)
    else:
        status()


if __name__ == "__main__":
    sys.exit(main())

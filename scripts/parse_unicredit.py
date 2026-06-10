#!/usr/bin/env python3
"""parse_unicredit.py — Legge un export Unicredit (.xls/.xlsx) e restituisce
transazioni pulite, pronte per la categorizzazione e l'inserimento in spese.db.

NON categorizza e NON tocca il database: si limita a leggere e ripulire.
Uso:
    python3 parse_unicredit.py <file.xls> [--sheet NOME] [--n 15]
"""
import argparse
import re
import sys
import warnings

import pandas as pd

warnings.filterwarnings("ignore")

# Colonne attese nel grezzo Unicredit (5 colonne sotto l'header).
RAW_COLS = ["data_registrazione", "data_valuta", "causale", "description_raw", "amount"]


def _find_header_row(df):
    """Trova l'indice della riga d'intestazione (quella con 'Causale')."""
    for i in range(min(15, len(df))):
        row = [str(c).strip().lower() for c in df.iloc[i].tolist()]
        if "causale" in row and "descrizione" in row:
            return i
    raise ValueError("Header Unicredit non trovato (manca 'Causale'/'Descrizione').")


def _clean_description(desc, causale):
    """Estrae (merchant, city) dalla descrizione grezza.

    POS (043): schema '... DI <VALUTA> <importo> <ESERCENTE> [CITTA]'.
    Altri codici: si tiene la prima etichetta significativa come merchant.
    """
    if not isinstance(desc, str):
        return (None, None)
    text = desc.strip()

    # Pattern POS: tutto ciò che segue 'DI <3 lettere> <numero>' è esercente (+ città).
    m = re.search(r"DI\s+[A-Z]{3}\s+[\d.,]+\s+(.*)$", text)
    if m:
        tail = m.group(1).strip()
        # Esercente e città sono separati da 2+ spazi; l'esercente può avere spazi singoli.
        parts = [p.strip() for p in re.split(r"\s{2,}", tail) if p.strip()]
        if not parts:
            return (None, None)
        if len(parts) == 1:
            return (parts[0], None)
        # primo = esercente, ultimo = città (gli intermedi rientrano nell'esercente)
        merchant = " ".join(parts[:-1])
        city = parts[-1]
        return (merchant, city)

    # Non-POS: prendi il primo blocco testuale come etichetta.
    parts = [p.strip() for p in re.split(r"\s{2,}", text) if p.strip()]
    return (parts[0] if parts else None, None)


def parse_file(path, sheet=0):
    """Legge il file e ritorna un DataFrame pulito con colonne RAW_COLS + merchant, city."""
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    h = _find_header_row(raw)
    df = raw.iloc[h + 1 :, : len(RAW_COLS)].copy()
    df.columns = RAW_COLS

    # Scarta righe senza importo (totali a lato, righe vuote, annotazioni).
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df = df[df["amount"].notna()].copy()

    # Date in ISO.
    for c in ("data_registrazione", "data_valuta"):
        df[c] = pd.to_datetime(df[c], errors="coerce").dt.strftime("%Y-%m-%d")

    df["causale"] = df["causale"].astype(str).str.strip()

    # Estrai merchant + city.
    mc = df.apply(lambda r: _clean_description(r["description_raw"], r["causale"]), axis=1)
    df["merchant"] = [x[0] for x in mc]
    df["city"] = [x[1] for x in mc]

    return df.reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--sheet", default=0)
    ap.add_argument("--n", type=int, default=15, help="righe da mostrare")
    a = ap.parse_args()
    try:
        sheet = int(a.sheet)
    except (ValueError, TypeError):
        sheet = a.sheet
    df = parse_file(a.file, sheet=sheet)
    print(f"Transazioni lette: {len(df)}")
    print(f"Causali: {df['causale'].value_counts().to_dict()}")
    print("\nAnteprima (causale | importo | merchant | city):")
    for _, r in df.head(a.n).iterrows():
        print(f"  {r['causale']:>4} | {r['amount']:>9.2f} | {str(r['merchant'])[:30]:30} | {r['city']}")


if __name__ == "__main__":
    sys.exit(main())

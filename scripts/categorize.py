#!/usr/bin/env python3
"""categorize.py — Assegna una categoria a ogni transazione usando il "cervello"
(vault/category_rules.yaml). Non tocca il database.

Logica:
  - causale != 043  -> causale_defaults
  - causale == 043  -> prima merchant_rule il cui 'match' è nel merchant normalizzato
  - nessun match    -> 'Uncategorized' (sono gli sconosciuti da chiedere)

Uso:
    python3 categorize.py <file.xls>        # mostra copertura + sconosciuti
"""
import argparse
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.dirname(__file__))
from parse_unicredit import parse_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_PATH = os.path.join(ROOT, "vault", "category_rules.yaml")


def normalize(merchant):
    """MAIUSCOLO, via punteggiatura e numeri-store, spazi compattati."""
    if not isinstance(merchant, str):
        return ""
    m = merchant.upper()
    m = re.sub(r"[^A-Z0-9 ]", " ", m)
    m = re.sub(r"\b\d+\b", " ", m)  # rimuovi token interamente numerici (id negozio)
    return re.sub(r"\s+", " ", m).strip()


def load_rules(path=RULES_PATH):
    with open(path) as f:
        return yaml.safe_load(f)


def categorize_one(causale, merchant, amount, rules):
    """Ritorna (categoria, exceptional).

    Una regola può avere condizioni opzionali sull'importo assoluto:
      abs_above: X  -> la regola vale solo se |importo| > X
      abs_below: X  -> la regola vale solo se |importo| < X
    Permette di mandare lo stesso esercente in categorie diverse (es. CROUS:
    importi grandi = affitto/Housing, importi piccoli = pasti/University Meals).
    """
    causale = str(causale).strip()
    if causale != "043":
        return (rules.get("causale_defaults", {}).get(causale, "Uncategorized"), False)
    norm = normalize(merchant)
    amt = abs(amount) if amount is not None else None
    for rule in rules.get("merchant_rules", []):
        if normalize(rule["match"]) not in norm:
            continue
        ab, bl = rule.get("abs_above"), rule.get("abs_below")
        if ab is not None and not (amt is not None and amt > ab):
            continue
        if bl is not None and not (amt is not None and amt < bl):
            continue
        return (rule["category"], bool(rule.get("exceptional", False)))
    return ("Uncategorized", False)


def categorize_df(df, rules=None):
    rules = rules or load_rules()
    res = df.apply(lambda r: categorize_one(r["causale"], r["merchant"], r["amount"], rules), axis=1)
    df = df.copy()
    df["category"] = [x[0] for x in res]
    df["exceptional"] = [x[1] for x in res]
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    a = ap.parse_args()
    df = categorize_df(parse_file(a.file))

    n = len(df)
    known = (df["category"] != "Uncategorized").sum()
    print(f"Transazioni: {n} | categorizzate: {known} ({100*known/n:.0f}%) | "
          f"sconosciute: {n-known}")

    print("\n### Spesa per categoria (solo righe categorizzate):")
    spend = df[df["category"] != "Uncategorized"].groupby("category")["amount"].agg(["size", "sum"])
    print(spend.sort_values("sum").to_string())

    unk = df[df["category"] == "Uncategorized"].copy()
    if len(unk):
        unk["norm"] = unk["merchant"].map(normalize)
        g = unk.groupby("norm").agg(n=("amount", "size"), tot=("amount", "sum")).sort_values("n", ascending=False)
        print(f"\n### Esercenti SCONOSCIUTI da categorizzare ({len(g)} unici):")
        print(g.to_string())


if __name__ == "__main__":
    sys.exit(main())

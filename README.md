# Expenditure Analyst

Pipeline personale per **pulire, categorizzare e tracciare nel tempo** gli estratti
conto bancari (export `.xls` Unicredit), con storico su SQLite, report mensili in
Markdown (Obsidian) e una dashboard locale Streamlit — installabile come app macOS.

> Questo repo contiene **solo il codice**: database, estratti conto, report e file di
> configurazione personali sono esclusi via `.gitignore`.

## Come funziona

```
export .xls ──▶ parser ──▶ categorizzazione ──▶ dedup ──▶ SQLite ──▶ export xlsx/csv
                              (regole YAML)                  │
                                                             ├──▶ report mensili (Markdown)
                                                             └──▶ dashboard (Streamlit)
```

- **`scripts/parse_unicredit.py`** — legge l'export grezzo, ripulisce le descrizioni
  verbose, estrae esercente e città.
- **`scripts/categorize.py`** — assegna le categorie con un "cervello" di regole YAML
  (match per sottostringa sull'esercente, prima-regola-vince, condizioni opzionali
  sull'importo). Le regole crescono a ogni import: più file si caricano, meno
  transazioni restano sconosciute.
- **`scripts/ledger.py`** — ingest idempotente: dedup tra file sovrapposti (hash su
  data+importo+descrizione+indice di occorrenza, per gestire i duplicati legittimi),
  inserimento in SQLite, archiviazione del grezzo, rigenerazione degli export.
  A fine ingest elenca le decisioni da prendere a mano.
- **`scripts/report.py`** — report mensile come nota Markdown: totali per categoria
  con confronto sul mese precedente, cluster, top spese, saldo rimborsi, conti aperti.
- **`scripts/dashboard.py`** — dashboard Streamlit in sola lettura: KPI, grafici
  (Plotly), tabella transazioni filtrabile.
- **`scripts/app/`** — build di una app macOS (`Spese.app`): doppio click → avvia il
  server e apre la dashboard in una finestra Chrome stile app.

## Concetti chiave

- **Categorie** definite in `categories.yaml`: 5 cluster (Essentials / Lifestyle /
  Education / Financial / Other), flag `spending` (esclude i movimenti tecnici dai
  totali) e flag `reimbursable` per il sistema dei rimborsi.
- **Rimborsi**: le spese "di base" vengono anticipate e rimborsate a conguaglio; il
  sistema traccia il saldo dare/avere. I rimborsi puntuali si registrano con segno
  positivo nella stessa categoria della spesa originaria, così i totali sono netti.
- **Conti con altre persone**: spese anticipate per altri si taggano nelle note
  (`NOME | descrizione`) e compaiono in una sezione dedicata di report e dashboard.
- **Idempotenza**: ri-importare lo stesso file (o file sovrapposti) non duplica nulla.

## Uso

```bash
# importare un estratto
python3 scripts/ledger.py ingest "Elenco_Movimenti.xls"

# report mensile (default: ultimo mese completo)
python3 scripts/report.py [YYYY-MM]

# dashboard
python3 -m streamlit run scripts/dashboard.py

# stato del database
python3 scripts/ledger.py status
```

Dipendenze: Python 3 con `pandas`, `xlrd>=2.0.1`, `pyyaml`, `openpyxl`,
`streamlit`, `plotly` (per la dashboard).

---

*Progetto personale, costruito passo-passo con Claude Code.*

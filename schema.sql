-- schema.sql — Struttura del database spese.db (SQLite)
-- Fonte di verità dello storico transazioni. Tutto in EUR.

CREATE TABLE IF NOT EXISTS transactions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    data_registrazione  TEXT    NOT NULL,                  -- ISO 'YYYY-MM-DD'
    data_valuta         TEXT,                              -- ISO 'YYYY-MM-DD'
    causale             TEXT,                              -- codice Unicredit: 043, 016, 048...
    merchant            TEXT,                              -- esercente pulito
    city                TEXT,                              -- città, se presente
    amount              REAL    NOT NULL,                  -- EUR, negativo = spesa
    category            TEXT    NOT NULL DEFAULT 'Uncategorized',
    exceptional         INTEGER NOT NULL DEFAULT 0,        -- 0/1 flag straordinari
    reimbursable        INTEGER,                           -- NULL = eredita dalla categoria; 0/1 = override manuale
    note                TEXT,                              -- annotazione libera
    description_raw     TEXT    NOT NULL,                  -- descrizione originale grezza (mai buttata)
    source_file         TEXT    NOT NULL,                  -- file di provenienza
    import_date         TEXT    NOT NULL,                  -- quando importata (ISO)
    dedup_hash          TEXT    NOT NULL UNIQUE            -- impronta anti-duplicato
);

CREATE INDEX IF NOT EXISTS idx_data_valuta ON transactions(data_valuta);
CREATE INDEX IF NOT EXISTS idx_category    ON transactions(category);

-- NOTA: la tabella `budgets` (previsto-vs-effettivo) sarà aggiunta in fase 2.
-- Lo schema attuale è già compatibile: i budget vivranno in una tabella separata,
-- senza modifiche a `transactions`.

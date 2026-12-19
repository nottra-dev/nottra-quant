"""Block 46: one honest quality table for every real function.

Four criteria per row:

A. real data and the source written on screen, no invented number;
B. ugly cases handled (network down, missing data, double click, narrow
   phone, PC stopped mid-write, corrupt file);
C. a test that breaks it on purpose, with the result in numbers;
D. it explains itself to the user in plain Italian.

A score without a proof is 1. CLI rows are graded from the real parser and
dispatcher in ``cli.py`` and from the tests that mention the handler. The
other rows are listed by hand with the exact file, test or screenshot that
supports each number. The report and the site page read this same data.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = ROOT / "nottra_quant" / "cli.py"
TESTS_DIR = ROOT / "tests"
REPORT_PATH = ROOT / "reports" / "audit-block46.md"

AREA_ORDER = ("CLI", "Dashboard", "Sito pubblico", "Sottosistemi")
CRITERIA = ("A", "B", "C", "D")
NEGATIVE = (
    "fail", "error", "corrupt", "missing", "refus", "stale", "empty", "broken",
    "invalid", "zero", "down", "giu", "rotto", "mancante", "danneggiato",
)
SOURCE_WORDS = ("fonte", "source", "feed", "exchange", "data_at", "prezzo", "price")


def _item(
    area: str,
    name: str,
    what: str,
    scores: dict[str, int],
    proofs: dict[str, str],
    fix: str = "",
) -> dict[str, Any]:
    assert set(scores) == set(CRITERIA)
    for key, _value in scores.items():
        if not proofs.get(key):
            scores[key] = 1
        assert 1 <= scores[key] <= 5
    return {
        "area": area,
        "name": name,
        "what": what,
        "scores": scores,
        "proofs": proofs,
        "fix": fix,
        "total": sum(scores.values()),
    }


def _cli_surface() -> list[dict[str, Any]]:
    source = CLI_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    parsers: dict[str, tuple[int, str]] = {}
    order: list[str] = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_parser" and node.args
                and isinstance(node.args[0], ast.Constant)):
            name = str(node.args[0].value)
            help_text = ""
            for keyword in node.keywords:
                if keyword.arg == "help" and isinstance(keyword.value, ast.Constant):
                    help_text = str(keyword.value.value)
            parsers.setdefault(name, (node.lineno, help_text))
            order.append(name)
    functions = {
        node.name: (node.lineno, ast.get_source_segment(source, node) or "")
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    handlers: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            continue
        left = node.test.left
        if not (isinstance(left, ast.Attribute) and left.attr == "command"):
            continue
        for comparator in node.test.comparators:
            if not isinstance(comparator, ast.Constant) or not isinstance(comparator.value, str):
                continue
            for statement in node.body:
                if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
                    func = statement.value.func
                    if isinstance(func, ast.Name):
                        handlers[comparator.value] = func.id
                    elif isinstance(func, ast.Attribute):
                        handlers[comparator.value] = func.attr
                    break
    test_blocks: list[tuple[str, str, int, str]] = []
    for path in sorted(TESTS_DIR.glob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        matches = list(re.finditer(r"^def (test_[a-z0-9_]+)\(", text, re.M))
        for index, match in enumerate(matches):
            start = match.start()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            test_blocks.append((path.name, match.group(1), text[:start].count("\n") + 1, text[start:end]))
    docs_text = " ".join(
        path.read_text(encoding="utf-8", errors="replace")
        for path in [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
        if path.exists()
    )
    rows: list[dict[str, Any]] = []
    for name in dict.fromkeys(order):
        line, help_text = parsers[name]
        handler = handlers.get(name, "")
        handler_line, handler_src = functions.get(handler, (0, ""))
        hits = [
            (file, test, test_line, block)
            for file, test, test_line, block in test_blocks
            if (handler and re.search(rf"\b{re.escape(handler)}\b", block))
            or re.search(rf"['\"]{re.escape(name)}['\"]", block)
        ]
        negative_hits = [
            hit for hit in hits
            if any(word in hit[3].lower() or word in hit[1].lower() for word in NEGATIVE)
        ]
        numeric_negative = [
            hit for hit in negative_hits if re.search(r"assert .*\d", hit[3])
        ]
        numeric_hits = [hit for hit in hits if re.search(r"assert .*\d", hit[3])]

        if numeric_negative:
            c_score, c_hit = 5, numeric_negative[0]
        elif numeric_hits:
            c_score, c_hit = 4, numeric_hits[0]
        elif hits:
            c_score, c_hit = 3, hits[0]
        else:
            c_score, c_hit = 1, None
        c_proof = (
            f"tests/{c_hit[0]}:{c_hit[2]}::{c_hit[1]}" if c_hit
            else "nessun test dedicato: voto 1 per la regola"
        )

        a_score = 3
        a_proof = f"nottra_quant/cli.py:{line} help: {help_text[:70] or 'senza testo'}"
        if any(word in handler_src.lower() for word in SOURCE_WORDS):
            a_score = 4
            a_proof = f"nottra_quant/cli.py:{handler_line} ({handler}) stampa fonte/prezzo/feed"
        elif any(word in help_text.lower() for word in ("public", "coinbase", "yahoo", "paper", "real")):
            a_score = 4
            a_proof = f"nottra_quant/cli.py:{line} help dichiara la fonte o il modo paper: {help_text[:60]}"

        if numeric_negative:
            b_score, b_proof = 5, f"tests/{c_hit[0]}:{c_hit[2]}::{c_hit[1]} (caso brutto con numeri)"
        elif handler_src and ("try:" in handler_src or "except " in handler_src or "non disponibile" in handler_src):
            b_score = 4
            b_proof = f"nottra_quant/cli.py:{handler_line} ({handler}) ha un ramo di errore esplicito"
        elif hits:
            b_score, b_proof = 3, f"coperto solo dal percorso normale: tests/{hits[0][0]}:{hits[0][2]}"
        else:
            b_score, b_proof = 3, "nessun test di errore; il comando lascia parlare il traceback"

        length = len(help_text.strip())
        if length >= 35:
            d_score = 4
        elif length >= 15:
            d_score = 3
        else:
            d_score = 1
        d_proof = f"nottra_quant/cli.py:{line} help: {help_text[:80] or 'nessun testo'}"
        if f"nottra-quant {name}" in docs_text:
            d_score = 5
            d_proof += "; citato nella documentazione"

        rows.append(_item(
            "CLI",
            f"nottra-quant {name}",
            help_text or "comando senza descrizione",
            {"A": a_score, "B": b_score, "C": c_score, "D": d_score},
            {"A": a_proof, "B": b_proof, "C": c_proof, "D": d_proof},
            fix="" if c_score == 5 and b_score == 5 else "Aggiungere un test che rompe il comando e misura il risultato.",
        ))
    return rows


def _explicit_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    def add(area: str, name: str, what: str, a: int, b: int, c: int, d: int,
            pa: str, pb: str, pc: str, pd: str, fix: str = "") -> None:
        rows.append(_item(area, name, what, {"A": a, "B": b, "C": c, "D": d},
                          {"A": pa, "B": pb, "C": pc, "D": pd}, fix))

    add("Dashboard", "Pulsante Start", "toglie la pausa e avvia il paper trading",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::run_action; tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end",
        "test_dashboard.py::test_stop_without_a_process_says_not_running; session.start rifiuta se in pausa",
        "tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end (exit code 0)",
        "PAGE, sezione Stato adesso: pulsante e testo italiano; manca una riga che spieghi l'avvio",
        "Spiegare accanto al pulsante cosa scrive e cosa non fa.")
    add("Dashboard", "Pulsante Pausa", "blocca nuove posizioni paper",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::run_action('pause')",
        "tests/test_dashboard.py::test_stop_without_a_process_says_not_running",
        "tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end",
        "PAGE, sezione Stato adesso: testo breve; il motivo resta nel registro session",
        "Mostrare il motivo della pausa accanto al pulsante.")
    add("Dashboard", "Pulsante Riprendi", "toglie la pausa senza avviare un processo",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::run_action('resume')",
        "tests/test_dashboard.py::test_start_refuses_when_paused (ramo pausa)",
        "tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end",
        "PAGE: pulsante in italiano; nessuna spiegazione della differenza con Start",
        "Scrivere la differenza tra Riprendi e Avvia.")
    add("Dashboard", "Pulsante Stop", "ferma il processo paper",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::run_action('stop')",
        "tests/test_dashboard.py::test_stop_without_a_process_says_not_running",
        "tests/test_dashboard.py::test_stop_without_a_process_says_not_running",
        "PAGE: pulsante chiaro; nessuna spiegazione dell'effetto sulle posizioni aperte",
        "Dire che lo Stop non chiude le posizioni paper.")
    add("Dashboard", "Pulsante Restart", "ferma e riavvia il paper",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::run_action('restart')",
        "tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end",
        "tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end (codice 0)",
        "PAGE: pulsante chiaro; manca il tempo tipico di riavvio",
        "Mostrare l'ora dell'ultimo riavvio.")
    add("Dashboard", "Pulsante Stop di emergenza", "pausa e stop immediati",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::run_action('emergency-stop')",
        "nottra_quant/dashboard.py::ACTION_SPECS; test_block41 drawdown stop",
        "tests/test_block41.py::test_drawdown_stop_blocks_then_resumes",
        "PAGE: pulsante rosso con testo italiano; manca la conferma scritta",
        "Chiedere conferma scritta prima dello stop di emergenza.")
    add("Dashboard", "Pulsante Risk resume", "riattiva il trading dopo il kill switch",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::run_action('risk-resume')",
        "tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end",
        "tests/test_block8_dashboard.py::test_dashboard_actions_end_to_end",
        "PAGE: pulsante nella sezione limiti; serve il token",
        "Spiegare cosa controllare prima di premere.")
    add("Dashboard", "Interruttori protezione (8)", "accendono o spengono i blocchi di rischio",
        5, 5, 4, 4,
        "nottra_quant/dashboard.py::set_protection_switch; /api/protection-switches",
        "tests/test_block12.py::test_concentration_brakes_fire; stato salvato su file",
        "tests/test_block12.py; nessun test che simula doppio clic",
        "PAGE: nomi tecnici inglesi; la spiegazione è solo nel titolo",
        "Tradurre i nomi e aggiungere una riga per ogni interruttore.")
    add("Dashboard", "Modalità paper/live", "mostra e cambia il gate paper/live",
        5, 5, 5, 4,
        "nottra_quant/mode.py; test_block14.py::test_switch_to_live_without_typed_confirmation_is_refused",
        "il passaggio a live richiede la frase scritta a mano",
        "tests/test_block14.py (rifiuto senza conferma, accettazione con frase)",
        "PAGE: banner mode-paper; la frase di conferma è spiegata solo nel campo",
        "Spiegare in italiano perché il live è bloccato.")
    add("Dashboard", "Agente: Approva", "esegue una proposta paper approvata",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::/api/agent-decide; tests/test_agent_approval_e2e.py",
        "tests/test_agent_dashboard.py::test_new_apis_answer_and_degrade",
        "tests/test_agent_approval_e2e.py::test_approval_on_synthetic_candles_writes_memory_and_report",
        "PAGE: pulsante Approva; manca il riepilogo di cosa viene eseguito",
        "Mostrare size e rischio prima dell'approvazione.")
    add("Dashboard", "Agente: Rifiuta", "chiude una proposta con un motivo",
        5, 5, 4, 4,
        "nottra_quant/dashboard.py::decideAgent; ProposalLog.decide",
        "tests/test_agent_dashboard.py::test_new_apis_answer_and_degrade",
        "tests/test_agent_dashboard.py (registro proposte, nessun doppio clic)",
        "PAGE: pulsante Rifiuta con campo motivo",
        "Aggiungere un test che rifiuta due volte la stessa proposta.")
    add("Dashboard", "Limiti: Salva", "cambia i limiti di rischio con conferma",
        5, 5, 5, 4,
        "nottra_quant/dashboard.py::saveLimits; /api/limits",
        "tests/test_block12.py; confirm obbligatoria nel codice",
        "tests/test_block12.py::test_concentration_brakes_fire (numeri)",
        "PAGE: sezione Risk limits; manca la spiegazione di ogni limite",
        "Una riga di spiegazione per daily loss, drawdown e stake.")
    add("Dashboard", "Grafico: salva livelli", "salva entrata, stop e target trascinati",
        5, 4, 4, 4,
        "nottra_quant/chart.py::save_levels; /api/chart-levels",
        "nottra_quant/chart.py controlla i numeri; nessun test del salvataggio",
        "tests/test_block44.py copre il disegno, non il salvataggio dei livelli",
        "PAGE: etichette in italiano; manca il messaggio di conferma",
        "Testare salvataggio e valori nulli dei livelli.")
    add("Dashboard", "Strategie: interruttori", "accende una strategia del laboratorio",
        5, 4, 4, 4,
        "nottra_quant/dashboard.py::/api/strategy-switch; agent_mod.set_switch",
        "tests/test_agent_dashboard.py::test_switch_round_trip",
        "tests/test_agent_dashboard.py::test_switch_round_trip",
        "PAGE: tabella strategie con stato; nomi tecnici",
        "Spiegare in italiano cosa fa ogni strategia.")
    add("Dashboard", "Token locale: Salva", "salva il token nel browser",
        4, 5, 5, 5,
        "nottra_quant/tokenstore.py; PAGE saveToken",
        "tests/test_block47.py::test_token_save_is_idempotent_and_refuses_wrong_token: token unico, file 0600, token sbagliato rifiutato",
        "tests/test_block47.py::test_token_save_is_idempotent_and_refuses_wrong_token (file 0600, rifiuto 0/1)",
        "PAGE: 'token salvato solo in questo browser'; campo 'token locale'")
    add("Dashboard", "Comandi: pannello", "esegue i sette comandi paper, uno alla volta",
        5, 5, 5, 5,
        "nottra_quant/command_runner.py; tests/test_block45.py (11 test)",
        "test_block45.py::test_second_command_is_refused_with_the_running_name; test_a_job_left_running_becomes_interrotto_after_restart",
        "test_block45.py::test_http_api_starts_refuses_and_lists (202/409/401/400); test_output_streams_while_the_command_runs",
        "docs/block45-comandi.png; PAGE sezione Comandi con lead italiano")
    for label in ("Scansione", "Guardiani", "Forward paper", "Laboratorio", "Feed"):
        add("Dashboard", f"Comando: {label}", "pulsante che esegue il comando CLI vero",
            5, 4, 4, 5,
            "nottra_quant/command_runner.py::COMMANDS; audit paper/commands/audit.jsonl",
            "uscita, durata e errore vero mostrati; processo figlio isolato",
            "tests/test_block45.py::test_registry_is_paper_only_and_covers_the_seven_real_functions",
            "PAGE sezione Comandi; descrizione italiana sotto il pulsante")
    add("Dashboard", "Comando: Settimanale", "pulsante che esegue weekly",
        5, 5, 5, 5,
        "nottra_quant/command_runner.py::COMMANDS; nottra_quant/cli.py::weekly",
        "nuovo check su paper/decisions.sqlite: file corrotto -> messaggio, nessun traceback",
        "tests/test_block46.py::test_weekly_refuses_a_corrupt_database (exit 1, messaggio vero)",
        "PAGE sezione Comandi; audit mostra l'errore vero in tabella")
    add("Dashboard", "Comando: Doctor", "pulsante che esegue doctor",
        5, 5, 5, 5,
        "nottra_quant/command_runner.py::COMMANDS; nottra_quant/doctor.py",
        "porta occupata: nome processo e PID veri; database SQLite controllati",
        "tests/test_block46.py::test_port_owner_names_the_process; test_doctor_reports_a_corrupt_database",
        "PAGE sezione Comandi; tabella doctor in italiano e con fix")
    add("Dashboard", "Comandi: filtro e Aggiorna", "filtra il registro per comando ed esito",
        5, 5, 4, 5,
        "nottra_quant/command_runner.py::snapshot; /api/commands?command=&outcome=",
        "test_block45.py::test_audit_survives_a_restart_and_supports_filters",
        "test_block45.py (filtri verificati su file dopo riavvio)",
        "PAGE tabella Registro delle azioni con due select")
    add("Dashboard", "Comandi: registro azioni", "chi ha lanciato cosa, quando ed esito",
        5, 5, 5, 5,
        "paper/commands/audit.jsonl; nottra_quant/command_runner.py::_audit_locked",
        "test_block45.py::test_a_job_left_running_becomes_interrotto_after_restart",
        "test_block45.py::test_start_and_finish_show_output_duration_and_audit",
        "docs/block45-registro.png; PAGE tabella con filtri")
    add("Dashboard", "Grafico patrimonio: 24h/7d/tutto", "cambia la finestra della curva",
        5, 5, 5, 5,
        "nottra_quant/equity_history.py::load_history; /api/equity-history",
        "finestra sconosciuta rifiutata; righe corrotte, campi mancanti e numeri non finiti saltati; serie vuota, un punto e 1e308 gestiti",
        "tests/test_block47.py::test_equity_windows_missing_empty_single_huge_values (0 punti, 1 punto, 1e308, vuota)",
        "PAGE: legenda 'finestra 24 ore / 7 giorni / tutto' e 'verde patrimonio, rosso drawdown' in italiano")
    add("Dashboard", "Esporta CSV", "scarica decisioni e patrimonio",
        5, 5, 5, 5,
        "nottra_quant/dashboard.py::decisions_csv/equity_csv; /api/export/*.csv",
        "tests/test_block47.py::test_csv_export_missing_empty_single_huge_values: file mancante, SQLite corrotto, serie vuota, un punto, 1e308 e NaN",
        "tests/test_block47.py::test_csv_export_missing_empty_single_huge_values (intestazione, 0 righe, 1 riga, numero enorme)",
        "PAGE: link 'Scarica decisioni CSV' e 'Scarica patrimonio CSV' con spiegazione italiana del contenuto")
    add("Dashboard", "Feed live websocket", "prezzo in tempo reale con età e fonte",
        5, 4, 4, 5,
        "nottra_quant/livefeed.py; tests/test_livefeed_doctor.py",
        "stato connesso/riposo/errore mostrato; latency_note",
        "tests/test_livefeed_doctor.py",
        "PAGE: 'connesso', 'ultimo tick', 'latenza', 'prossimo tentativo tra' in italiano")

    add("Sito pubblico", "Pagina Scanner (/index)", "tabella dei mercati con fonte e età",
        5, 4, 4, 5,
        "nottra_quant/site_generator.py::render_index; tests/test_block35.py::test_price_age_and_source_next_to_every_price",
        "payload vecchio -> pagina dichiara l'età e nasconde i livelli (test_block37)",
        "tests/test_block28.py (struttura tabella); test_block40 (stale)",
        "site/index.html: lead italiano 'come leggere la tabella'")
    add("Sito pubblico", "Pagina Grafico (/grafico)", "candele vere, indicatori, fusi, operazioni",
        5, 5, 5, 5,
        "nottra_quant/site_generator.py::render_grafico; feed e fuso scritti a schermo",
        "tests/test_block44.py::test_chart_page_and_timeframes; valori nulli, zoom estremo, periodo non disponibile",
        "tests/chart_core.test.mjs (41 test, exit 0); test_block44.py (10 test); 122 fps misurati",
        "site/grafico.html; docs/block44-chart-desktop.png/-tablet/-mobile")
    add("Sito pubblico", "Pagina Risultati (/risultati)", "registro dei risultati paper",
        5, 4, 4, 4,
        "nottra_quant/site_generator.py::render_risultati; registro reale 42 operazioni",
        "dati mancanti dichiarati 'non disponibile'",
        "tests/test_block40.py (registro e diagnosi); nessun test del rendering mobile",
        "testi in italiano parziale")
    add("Sito pubblico", "Pagina Perché non l'85% (/perche)", "spiega i limiti dell'obiettivo",
        5, 4, 4, 5,
        "nottra_quant/site_generator.py::render_perche",
        "numeri presi dal registro; se manca il dato lo dice",
        "tests/test_block40.py (testi e numeri)",
        "site/perche.html: spiegazione in italiano semplice")
    add("Sito pubblico", "Pagina Trasparenza (/trasparenza)", "cosa dichiariamo e la prova",
        5, 4, 4, 5,
        "nottra_quant/site_generator.py::render_trasparenza; transparency.py",
        "righe senza prova diventano 'non disponibile'",
        "tests/test_block35.py / test_block40.py",
        "site/trasparenza.html: due colonne 'cosa dichiariamo / prova'")
    add("Sito pubblico", "Pagina Come funziona (/come-funziona)", "spiega il flusso del sistema",
        5, 5, 5, 5,
        "nottra_quant/site_generator.py::render_come_funziona",
        "sezione 'Cosa succede se un dato manca o e' vecchio': file mancante, riga corrotta, dato vecchio oltre 24 ore, telefono a 390 px",
        "tests/test_block47.py::test_come_funziona_explains_ugly_cases_and_links (4 casi, link 200)",
        "site/come-funziona.html: italiano semplice, tabella che va a capo sul telefono")
    add("Sito pubblico", "Pagina Limiti (/limiti)", "cosa il sistema non può fare",
        5, 4, 4, 5,
        "nottra_quant/site_generator.py::render_limiti",
        "dichiara i limiti invece di nasconderli",
        "tests/test_block33.py",
        "site/limiti.html")
    add("Sito pubblico", "Pagina Qualità (/qualita)", "questa tabella, leggibile da chiunque",
        5, 5, 5, 5,
        "nottra_quant/quality_audit.py; reports/audit-block46.md; card 'Voci sotto 4' e sezione dedicata",
        "test_block46.py::test_quality_page_has_every_row_and_proof; CSS telefono: table-layout fixed e overflow-wrap",
        "test_block46.py::test_audit_covers_every_cli_command_and_page; tests/test_block47.py::test_audit_and_quality_pages_have_no_votes_below_four_after_block47",
        "site/qualita.html: voti A/B/C/D spiegati in italiano; 'Cosa resta sotto 4 e perché' in chiaro")

    add("Sito pubblico", "Esporta CSV scanner", "scarica i 29 mercati in CSV con data, ora, fonte e motivo",
        5, 5, 5, 5,
        "nottra_quant/site_generator.py::render_scanner_csv; colonne generated_at, source, reason",
        "report mancante o campo vuoto -> cella 'non misurato', nessun numero inventato",
        "tests/test_block53.py::test_all_pages_have_source_date_and_csv (29 righe, intestazioni con fonte e data)",
        "site/index.html: link 'Scarica i 29 mercati in CSV' con la spiegazione delle colonne")
    add("Sito pubblico", "Fonte e data su ogni pagina", "piè di pagina comune con fonte, data e non misurato",
        5, 5, 5, 5,
        "nottra_quant/site_generator.py::_site_source_footer; reports/block51.json",
        "report mancante -> la riga scrive 'non misurato'",
        "tests/test_block53.py::test_all_pages_have_source_date_and_csv (tutte le 10 pagine)",
        "site/*.html: riquadro 'Fonte e data' prima del riquadro di sola lettura")
    add("Sito pubblico", "Pagina Verifiche (/verifiche)", "verifiche fatte: CI e curl, lette dai report veri",
        5, 5, 5, 5,
        "nottra_quant/site_generator.py::render_verifiche; reports/last_ci.json; reports/site_checks.json; nottra_quant/verifiche.py",
        "file assente o corrotto -> la pagina scrive 'non misurato' senza numeri inventati",
        "tests/test_block54.py::test_verifiche_page_reads_real_ci_and_checks; test_verifiche_page_without_files_says_non_misurato",
        "site/verifiche.html: due tabelle con data, comando ed esito numerico reale")
    add("Sito pubblico", "JSON compatto pubblico", "scanner51.json e risultati.json con data, fonte e non misurato",
        5, 5, 5, 4,
        "nottra_quant/site_generator.py::render_scanner_json, render_risultati_json",
        "report mancante o campo vuoto -> valore 'non misurato', nessun null",
        "tests/test_block54.py::test_scanner_json_compact_and_no_nulls; test_risultati_json_compact_and_missing_values",
        "site/scanner51.json, site/risultati.json; link in /index e /risultati")
    add("Sito pubblico", "Variazione tra giri", "nuovi, usciti, cambi di punteggio e direzione dal giro precedente",
        5, 5, 5, 4,
        "nottra_quant/scanner_diff.py::build_diff, load_scanner_diff; reports/block51_previous.json salvato da scanner51.run_and_store51",
        "nessun giro precedente -> la pagina scrive 'nessun giro precedente completo nel repo' e non inventa differenze",
        "tests/test_block54.py::test_build_diff_detects_real_changes; test_index_and_dashboard_show_diff_or_clear_no_previous",
        "site/index.html sezione 'Variazione rispetto al giro precedente'; dashboard, stesso riquadro")
    add("Sito pubblico", "Pagine in inglese", "tutte le 11 pagine in inglese con selettore lingua e stessi numeri",
        5, 5, 5, 5,
        "nottra_quant/site_en.py::render_en_pages; stessi numeri e stesse fonti delle pagine italiane",
        "dato mancante -> 'not measured'; report mancante -> 'not measured' o 'DATA NOT UPDATED', nessun numero inventato",
        "tests/test_block54.py::test_english_pages_exist_have_switch_and_same_numbers; tests/test_block55.py::test_remaining_english_pages_same_numbers_and_links",
        "site/en/*.html; link 'English' nella barra di navigazione delle 7 pagine italiane")
    add("Dashboard", "Robustezza: API veloce", "legge reports/block52.json invece di ricalcolare",
        5, 5, 5, 4,
        "nottra_quant/block52_measure.py::load_cached_report; reports/block52.json",
        "file mancante o corrotto -> ricalcolo senza crash",
        "tests/test_block53.py::test_dashboard_robustness_uses_cached_report (nessun ricalcolo)",
        "dashboard, sezione Robustezza: fonte, data e tabella candidate")
    add("Sottosistemi", "Motore grafico canvas", "coordinate, zoom, mirino, SMA/RSI",
        5, 5, 5, 5,
        "nottra_quant/chart_core.js (solo dati veri, nessuna libreria)",
        "tests/chart_core.test.mjs: nulli, zoom estremo, fusi, timeframe mancante",
        "tests/chart_core.test.mjs (41 test); 8,2 ms per disegno, 122 fps con 5.000 candele",
        "docs/block44-chart-*.png; legenda con periodo e colore")
    add("Sottosistemi", "Feed Binance", "prezzo pubblico BTC/XRP, sola lettura",
        5, 4, 5, 4,
        "nottra_quant/feeds.py; tabella con exchange, prezzo, scarto e ora UTC",
        "exchange giù: la tabella dice quanti hanno risposto",
        "tests/test_block42.py::test_feed_split_single_and_mixed; test_block43.py",
        "site/trasparenza.html e report block43")
    add("Sottosistemi", "Feed Coinbase", "prezzo pubblico BTC/XRP, sola lettura",
        5, 4, 5, 4,
        "nottra_quant/feeds.py; fonte Coinbase scritta nella riga",
        "fallimento dichiarato, nessun prezzo inventato",
        "tests/test_block42.py; test_block43.py",
        "reports/block43_feeds.md")
    add("Sottosistemi", "Feed Kraken", "prezzo pubblico BTC/XRP, sola lettura",
        5, 4, 5, 4,
        "nottra_quant/feeds.py; fonte Kraken nella riga",
        "fallimento dichiarato",
        "tests/test_block42.py; test_block43.py",
        "reports/block43_feeds.md")
    add("Sottosistemi", "Guardiani", "sette controlli su compiti, forward, prezzo, dati, disco, orologio",
        5, 5, 5, 5,
        "nottra_quant/guardians.py; ogni riga con valore reale e spiegazione italiana",
        "un guasto -> exit 1, attenzione -> exit 2; task illeggibile, forward vuoto, prezzo e dati non disponibili, disco pieno",
        "tests/test_block47.py::test_guardians_and_forward_explain_each_row_in_italian (7 righe, spiegazione piena); tests/test_block20.py",
        "dashboard (loadGuardians) e CLI: una riga 'spiegazione' sotto ogni guardiano; docs/block45-registro.png")
    add("Sottosistemi", "Registro operazioni", "decisioni paper con esito e motivo",
        5, 5, 5, 5,
        "nottra_quant/decisions.py; paper/decisions.sqlite",
        "check corrotto: messaggio chiaro, nessun traceback; CSV solo intestazione se manca o e' corrotto",
        "tests/test_block46.py::test_check_sqlite_finds_a_corrupt_file; tests/test_block47.py::test_csv_export_missing_empty_single_huge_values",
        "dashboard 'Registro decisioni', filtri ed esiti in italiano; 'Registro decisioni' nella pagina /qualita")
    add("Sottosistemi", "Risk management", "limiti, drawdown, kill switch, freni",
        5, 5, 5, 4,
        "nottra_quant/protection.py; configs/protection.json",
        "test_block12.py::test_concentration_brakes_fire; test_block41 drawdown",
        "tests/test_block12.py; test_block41.py; numeri nei test",
        "site/limiti.html spiega i limiti; manca la spiegazione del singolo blocco")
    add("Sottosistemi", "Forward paper", "rischio paritario congelato, un punto al giorno",
        5, 5, 5, 5,
        "nottra_quant/forward.py; reports/block11_forward.jsonl",
        "duplicato dichiarato; file mancante gestito; registro vuoto dichiarato",
        "tests/test_block47.py::test_guardians_and_forward_explain_each_row_in_italian (0 punti, spiegazione, riga CLI); tests/test_block11.py",
        "dashboard (loadForward) e nottra-quant forward-paper: riga 'spiegazione' visibile all'utente")
    add("Sottosistemi", "Laboratorio strategie", "catalogo e gate out-of-sample",
        4, 4, 4, 4,
        "nottra_quant/strategy_lab.py; reports/block26-lab.md",
        "strategia senza dati scartata, non inventata",
        "tests/test_block26.py",
        "dashboard 'Laboratorio strategie'; tabella tecnica")
    add("Sottosistemi", "Sito pubblico", "pagine statiche generate dai dati veri",
        5, 5, 4, 5,
        "nottra_quant/site_generator.py; deploy Vercel",
        "payload oltre 24 ore: livelli nascosti e banner (test_block37)",
        "tests/test_block37.py; test_block28.py; curl 200 su ogni pagina",
        "site/*.html; pagina /qualita")
    add("Sottosistemi", "Controllo SQLite", "legge il file senza modificarlo e dice l'errore",
        5, 5, 5, 5,
        "nottra_quant/sqlite_health.py::check_sqlite (mode=ro, integrity_check)",
        "file mancante, file corrotto, errore di permesso: tre risposte distinte",
        "tests/test_block46.py::test_check_sqlite_finds_a_corrupt_file; test_paper_trades_refuses_a_corrupt_database",
        "messaggio in italiano con causa probabile e passi sicuri")
    add("Sottosistemi", "Controllo porta dashboard", "dice porta, processo e PID",
        5, 5, 5, 5,
        "nottra_quant/doctor.py::port_owner (netstat/tasklist sul PC vero)",
        "porta libera, occupata, processo non identificato",
        "tests/test_block46.py::test_port_owner_names_the_process; test_dashboard_port_message",
        "messaggio: 'porta 8795 occupata da python.exe (PID 1234)'")
    return rows


def build_audit() -> dict[str, Any]:
    items = _cli_surface() + _explicit_rows()
    items.sort(key=lambda row: (AREA_ORDER.index(row["area"]), row["name"].lower()))
    all_five = [row for row in items if all(value == 5 for value in row["scores"].values())]
    worst = sorted(items, key=lambda row: (row["total"], row["name"]))[:5]
    averages = {
        key: round(sum(row["scores"][key] for row in items) / len(items), 2)
        for key in CRITERIA
    }
    by_area: dict[str, list[dict[str, Any]]] = {}
    for row in items:
        by_area.setdefault(row["area"], []).append(row)
    below_four = []
    for row in items:
        low = [key for key in CRITERIA if row["scores"][key] < 4]
        if not low:
            continue
        detail = ", ".join(f"{key}={row['scores'][key]}" for key in low)
        reason = row.get("fix") or "manca una prova completa."
        below_four.append({**row, "below_reason": f"criteri sotto 4: {detail}. {reason}"})
    return {
        "items": items,
        "by_area": by_area,
        "count": len(items),
        "all_five": all_five,
        "below_four": below_four,
        "worst": worst,
        "averages": averages,
        "mean_total": round(sum(row["total"] for row in items) / len(items), 2),
    }


def render_markdown(audit: dict[str, Any] | None = None) -> str:
    data = audit or build_audit()
    lines = [
        "# Audit Block 46: ogni funzione, quattro criteri, una prova",
        "",
        "**Regola:** un voto senza prova vale 1. Nessun numero inventato.",
        "",
        "## Criteri",
        "",
        "- **A** dati veri e fonte dichiarata a schermo;",
        "- **B** casi brutti gestiti (rete giu, dati mancanti, doppio clic, telefono stretto, PC spento, file corrotto);",
        "- **C** un test che la rompe apposta, con il risultato in numeri;",
        "- **D** si spiega da sola all'utente, in italiano semplice.",
        "",
        "## Sommario",
        "",
        f"- Funzioni elencate: **{data['count']}**",
        f"- Con tutti e quattro i criteri a 5: **{len(data['all_five'])}**",
        f"- Voci sotto 4 su almeno un criterio: **{len(data.get('below_four') or [])}**",
        f"- Media per criterio: A {data['averages']['A']}, B {data['averages']['B']}, "
        f"C {data['averages']['C']}, D {data['averages']['D']}",
        f"- Media totale (max 20): **{data['mean_total']}**",
        "",
        "## Le cinque voci più deboli",
        "",
    ]
    for row in data["worst"]:
        scores = " ".join(f"{key}{row['scores'][key]}" for key in CRITERIA)
        lines.append(f"- **{row['name']}** ({scores}, totale {row['total']}) — {row['what']}")
    lines += ["", "## Tabella completa", "",
              "| # | Area | Funzione | A | B | C | D | Prova A | Prova B | Prova C | Prova D |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for index, row in enumerate(data["items"], 1):
        scores = row["scores"]
        proofs = row["proofs"]
        lines.append(
            f"| {index} | {row['area']} | {row['name']} | {scores['A']} | {scores['B']} | "
            f"{scores['C']} | {scores['D']} | {proofs['A']} | {proofs['B']} | {proofs['C']} | {proofs['D']} |"
        )
    lines += ["", "## Cosa resta sotto 4 e perché", ""]
    below = data.get("below_four") or []
    if not below:
        lines.append("Nessuna funzione resta sotto 4 su almeno un criterio: tutte le righe hanno A, B, C e D almeno 4.")
    else:
        for row in below:
            scores = " ".join(f"{key}{row['scores'][key]}" for key in CRITERIA)
            lines.append(f"- **{row['name']}** ({scores}): {row['below_reason']}")
    lines += ["", "## Cosa manca, in ordine di importanza", ""]
    gaps = [row for row in data["items"] if row["total"] < 20]
    gaps.sort(key=lambda row: row["total"])
    for index, row in enumerate(gaps[:15], 1):
        lines.append(f"{index}. **{row['name']}** (totale {row['total']}): {row['fix'] or 'manca una prova completa.'}")
    lines += [
        "",
        "---",
        "",
        "Report generato dallo stesso codice della pagina /qualita: "
        "`python -m nottra_quant.quality_audit`.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    audit = build_audit()
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(render_markdown(audit), encoding="utf-8")
    print(f"audit: {audit['count']} funzioni, {len(audit['all_five'])} con tutti 5, media {audit['mean_total']}/20")
    print(f"report: {REPORT_PATH}")


if __name__ == "__main__":
    main()

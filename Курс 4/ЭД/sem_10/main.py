from __future__ import annotations

import argparse
import hashlib
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parent
DEFAULT_DATASHEETS = ROOT / "datasheets"
DEFAULT_DATABASE = ROOT / "component_index.sqlite3"
DEFAULT_REPORT = ROOT / "replacement_report.md"

PROFILES = [
    {
        "id": "LM2596-5.0",
        "target_pattern": r"\bLM\s*2596\b",
        "target_package": "TO-263-5",
        "candidate": "LM2576-5.0",
        "candidate_pattern": r"\bLM\s*2576(?:xx)?\b",
        "candidate_package": "TO-263-5",
        "pinout": "VIN, OUTPUT, GND, FEEDBACK, ON/OFF",
        "source_pinout_terms": ("PIN FUNCTIONS", "VIN", "ON/OFF"),
        "candidate_pinout_terms": ("PIN FUNCTIONS", "VIN", "ON/OFF"),
        "source_package_terms": ("LM2596S-5.0", "TO-263", "KTT"),
        "candidate_package_terms": ("LM2576S-5.0", "TO-263", "KTT"),
        "candidate_cap_terms": (),
        "source_difference_terms": ("150-kHz", "LM2596"),
        "difference": (
            "LM2576-5.0 имеет частоту переключения 52 kHz, тогда как "
            "LM2596-5.0 работает на 150 kHz. Номинальный ток до 3 A и "
            "фиксированный выход 5 V совпадают, но дроссель, диод и "
            "конденсаторы преобразователя нужно перепроверить для частоты 52 kHz."
        ),
        "table_difference": (
            "150 kHz → 52 kHz; 3 A и 5 V совпадают. Проверить силовую обвязку."
        ),
        "difference_terms": ("52 kHz", "150 kHz"),
        "status": "Условная замена: корпус и назначение выводов совпадают.",
        "risk": (
            "До монтажа проверить входной диапазон, ток нагрузки, тепловой режим "
            "и устойчивость/пульсации существующей обвязки на частоте 52 kHz."
        ),
    },
    {
        "id": "LM317",
        "target_pattern": r"\bLM\s*317\b",
        "target_package": "TO-220-3",
        "candidate": "LM1086-ADJ",
        "candidate_pattern": r"\bLM\s*1086\b",
        "candidate_package": "TO-220-3",
        "pinout": "ADJ, OUTPUT, INPUT",
        "source_pinout_terms": ("PIN CONFIGURATION", "TO-220", "ADJUST", "INPUT"),
        "candidate_pinout_terms": ("same pin-out", "LM317", "TO-220"),
        "source_package_terms": ("TO-220", "ADJUST", "INPUT"),
        "candidate_package_terms": ("TO-220", "Adjustment", "Input"),
        "candidate_cap_terms": ("Stable with Ceramic Output Capacitor", "ESR"),
        "source_difference_terms": ("1.5A", "1.25V", "LM317"),
        "difference": (
            "LM1086-ADJ — LDO с падением напряжения до 1.5 V при 1.5 A; "
            "datasheet указывает максимальное входное напряжение до 29 V и "
            "стабильность с выходным керамическим конденсатором с ESR. LM317 "
            "заявлен для регулировки 1.25–37 V, поэтому верхний диапазон нужно сверить."
        ),
        "table_difference": (
            "LM1086: dropout до 1.5 V при 1.5 A, вход до 29 V; "
            "выходной диапазон и конденсатор проверить относительно LM317."
        ),
        "difference_terms": ("1.5 V", "1.5 A", "output capacitor"),
        "status": "Условная замена: производитель прямо указывает тот же pin-out.",
        "risk": (
            "Сверить минимальный запас вход-выход, выходную емкость/ESR, "
            "ток нагрузки и тепловой режим. Если на плате нет требуемого "
            "конденсатора, без изменения платы замена не подтверждена."
        ),
    },
    {
        "id": "ULN2003A",
        "target_pattern": r"\bULN\s*2003A?\b|\bULN200x\b",
        "target_package": "SOIC-16",
        "candidate": None,
        "candidate_pattern": None,
        "candidate_package": None,
        "pinout": "7 входов, 7 выходов Дарлингтона, COM и GND",
        "source_pinout_terms": ("PIN CONFIGURATION", "1B", "7B", "COM", "SOIC"),
        "candidate_pinout_terms": (),
        "source_package_terms": ("ULN2003A", "SOIC"),
        "candidate_package_terms": (),
        "candidate_cap_terms": (),
        "source_difference_terms": (),
        "difference": None,
        "table_difference": "Замена не подтверждена: другой datasheet с тем же pinout не найден.",
        "difference_terms": (),
        "status": "Безопасная замена в этой базе не найдена.",
        "risk": (
            "В датасете есть семейство ULN200x, но нет даташита независимой "
            "совместимой сборки с подтвержденными SOIC-16, 7 каналами и тем же "
            "назначением выводов. Обозначение семейства в исходном datasheet "
            "не подтверждает наличие альтернативного производителя или иной "
            "совместимой модели в предоставленной базе."
        ),
    },
]

EXTRA_PROFILE = {
    "id": "ADL5542",
    "target_pattern": r"\bADL5542\b",
    "target_package": "LFCSP-8",
    "candidate": None,
    "candidate_pattern": None,
    "candidate_package": None,
    "pinout": "ВЧ вход/выход и отдельные выводы питания/земли",
    "source_pinout_terms": ("PIN CONFIGURATION", "RFIN", "RFOUT", "VPOS"),
    "candidate_pinout_terms": (),
    "source_package_terms": ("8-lead LFCSP", "ADL5542"),
    "candidate_package_terms": (),
    "candidate_cap_terms": (),
    "source_difference_terms": ("ADL5541", "15 dB"),
    "difference": None,
    "table_difference": (
        "ADL5541 указан как pin-compatible, но его усиление 15 dB вместо 20 dB; "
        "отдельного datasheet ADL5541 в базе нет."
    ),
    "difference_terms": (),
    "status": "Дополнительная позиция: совместимая замена в базе не найдена.",
    "risk": (
        "На стр. 1 datasheet указан pin-compatible ADL5541 с усилением 15 dB "
        "вместо 20 dB у ADL5542, но отдельного datasheet ADL5541 в базе нет. "
        "Поэтому нельзя проверить частотные/электрические пределы кандидата и "
        "допустимость потери 5 dB усиления; для ВЧ-узла этого недостаточно."
    ),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    relative_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    title TEXT NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    error TEXT,
    indexed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL,
    text TEXT NOT NULL,
    UNIQUE(document_id, page_number)
);
CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    text,
    content='pages',
    content_rowid='id'
);
"""


def connect(database: Path) -> sqlite3.Connection:
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)
    return connection


@contextmanager
def database_session(database: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(database)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_metadata(reader: PdfReader) -> str:
    metadata = reader.metadata
    title = str(metadata.title or "").strip() if metadata else ""
    if not title:
        title = "Без названия"
    return title


def remove_document_pages(connection: sqlite3.Connection, document_id: int) -> None:
    page_ids = [
        row["id"]
        for row in connection.execute(
            "SELECT id FROM pages WHERE document_id = ?", (document_id,)
        )
    ]
    connection.executemany(
        "DELETE FROM pages_fts WHERE rowid = ?", ((page_id,) for page_id in page_ids)
    )
    connection.execute("DELETE FROM pages WHERE document_id = ?", (document_id,))


def index_pdf(
    connection: sqlite3.Connection, pdf: Path, base: Path, force: bool
) -> tuple[str, str | None]:
    relative_path = pdf.relative_to(base).as_posix()
    file_hash = digest_file(pdf)
    previous = connection.execute(
        "SELECT id, sha256 FROM documents WHERE relative_path = ?", (relative_path,)
    ).fetchone()
    if previous and previous["sha256"] == file_hash and not force:
        return "unchanged", None

    document_id = previous["id"] if previous else None
    try:
        reader = PdfReader(str(pdf), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("PDF защищен паролем и не может быть извлечен")
        title = normalized_metadata(reader)
        pages = [(number, page.extract_text() or "") for number, page in enumerate(reader.pages, 1)]
    except Exception as error:
        message = f"{type(error).__name__}: {error}"
        if document_id is None:
            connection.execute(
                """INSERT INTO documents
                   (relative_path, sha256, title, page_count, status, error, indexed_at)
                   VALUES (?, ?, ?, 0, 'error', ?, ?)""",
                (relative_path, file_hash, "Без названия", message, utc_now()),
            )
        else:
            remove_document_pages(connection, document_id)
            connection.execute(
                """UPDATE documents SET sha256=?, title=?, page_count=0,
                   status='error', error=?, indexed_at=? WHERE id=?""",
                (file_hash, "Без названия", message, utc_now(), document_id),
            )
        return "error", f"{relative_path}: {message}"

    if document_id is None:
        cursor = connection.execute(
            """INSERT INTO documents
               (relative_path, sha256, title, page_count, status, error, indexed_at)
               VALUES (?, ?, ?, ?, 'ok', NULL, ?)""",
            (relative_path, file_hash, title, len(pages), utc_now()),
        )
        document_id = cursor.lastrowid
    else:
        remove_document_pages(connection, document_id)
        connection.execute(
            """UPDATE documents SET sha256=?, title=?, page_count=?,
               status='ok', error=NULL, indexed_at=? WHERE id=?""",
            (file_hash, title, len(pages), utc_now(), document_id),
        )

    for page_number, text in pages:
        cursor = connection.execute(
            "INSERT INTO pages(document_id, page_number, text) VALUES (?, ?, ?)",
            (document_id, page_number, text),
        )
        connection.execute(
            "INSERT INTO pages_fts(rowid, text) VALUES (?, ?)", (cursor.lastrowid, text)
        )
    return "indexed", None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_index(datasheets: Path, database: Path, force: bool = False) -> int:
    if not datasheets.is_dir():
        raise FileNotFoundError(f"Каталог datasheet не найден: {datasheets}")
    pdfs = sorted(path for path in datasheets.rglob("*") if path.is_file() and path.suffix.lower() == ".pdf")
    if not pdfs:
        raise FileNotFoundError(f"В каталоге нет PDF: {datasheets}")

    indexed = unchanged = errors = removed = 0
    relative_paths = {pdf.relative_to(datasheets).as_posix() for pdf in pdfs}
    with database_session(database) as connection:
        for number, pdf in enumerate(pdfs, 1):
            status, error = index_pdf(connection, pdf, datasheets, force)
            if status == "indexed":
                indexed += 1
            elif status == "unchanged":
                unchanged += 1
            else:
                errors += 1
                print(error, file=sys.stderr)
            if number % 25 == 0 or number == len(pdfs):
                print(f"Обработано {number}/{len(pdfs)} PDF")
        for row in connection.execute("SELECT id, relative_path FROM documents").fetchall():
            if row["relative_path"] not in relative_paths:
                remove_document_pages(connection, row["id"])
                connection.execute("DELETE FROM documents WHERE id=?", (row["id"],))
                removed += 1

    print(
        f"Индексирование завершено: новых/обновленных {indexed}, без изменений "
        f"{unchanged}, удаленных {removed}, ошибок {errors}"
    )
    print(f"SQLite: {database}")
    return errors


def search_pages(
    connection: sqlite3.Connection, query: str, limit: int = 20
) -> list[sqlite3.Row]:
    words = re.findall(r"[\w-]+", query, flags=re.UNICODE)
    if not words:
        return []
    fts_query = " AND ".join(f'"{word.replace(chr(34), "")}"' for word in words)
    return list(
        connection.execute(
            """SELECT d.relative_path, d.title, p.page_number, p.text
               FROM pages_fts f
               JOIN pages p ON p.id = f.rowid
               JOIN documents d ON d.id = p.document_id
               WHERE pages_fts MATCH ? AND d.status = 'ok'
               ORDER BY d.title, p.page_number LIMIT ?""",
            (fts_query, limit),
        )
    )


def document_matches(
    connection: sqlite3.Connection, pattern: str
) -> list[sqlite3.Row]:
    regex = re.compile(pattern, re.IGNORECASE)
    documents = list(
        connection.execute(
            "SELECT id, relative_path, title FROM documents WHERE status='ok' ORDER BY title"
        )
    )
    matched = [document for document in documents if regex.search(document["title"])]
    if matched:
        return matched

    tokens = re.findall(r"[A-Za-z0-9]+", pattern)
    if not tokens:
        return []
    fallback = search_pages(connection, tokens[-1], limit=100)
    ids = {row["relative_path"] for row in fallback if regex.search(row["text"])}
    return [document for document in documents if document["relative_path"] in ids]


def document_pages(
    connection: sqlite3.Connection, document_id: int
) -> list[sqlite3.Row]:
    return list(
        connection.execute(
            """SELECT page_number, text FROM pages
               WHERE document_id=? ORDER BY page_number""",
            (document_id,),
        )
    )


def contains_package(text: str, package: str) -> bool:
    patterns = {
        "TO-263-5": r"\bTO[\s-]?263\b|\bD(D)?PAK\b|\bKTT\b",
        "TO-220-3": r"\bTO[\s-]?220\b|\bNDE\b",
        "SOIC-16": r"\bSOIC[\s-]?16\b|\bSOP\s*\(?16\b|\bSO\s*\(?16\b",
        "LFCSP-8": r"\bLFCSP\b|\bCP-8\b",
    }
    return bool(re.search(patterns[package], text, re.IGNORECASE))


def find_evidence(
    pages: Iterable[sqlite3.Row], terms: Iterable[str], max_chars: int = 330
) -> tuple[int, str] | None:
    terms = tuple(terms)
    ranked: list[tuple[int, int, str]] = []
    for page in pages:
        text = re.sub(r"\s+", " ", page["text"]).strip()
        lowered = text.casefold()
        score = sum(1 for term in terms if term.casefold() in lowered)
        if score == 0:
            continue
        anchor = lowered.find(terms[0].casefold()) if terms else -1
        if anchor < 0:
            anchor = min(
                lowered.find(term.casefold())
                for term in terms
                if term.casefold() in lowered
            )
        start = max(0, anchor - 100)
        snippet = text[start : start + max_chars]
        ranked.append((score, -page["page_number"], snippet))
    if not ranked:
        return None
    score, negative_page, snippet = max(ranked, key=lambda item: (item[0], item[1]))
    return -negative_page, snippet


def best_document(
    connection: sqlite3.Connection, pattern: str
) -> sqlite3.Row | None:
    documents = document_matches(connection, pattern)
    if not documents:
        return None
    return documents[0]


def render_row(connection: sqlite3.Connection, profile: dict) -> list[str]:
    lines = [f"### {profile['id']}", "", f"- Требуемый корпус: **{profile['target_package']}**"]
    sources = document_matches(connection, profile["target_pattern"])
    if not sources:
        lines += ["- **Статус:** в базе не найден исходный datasheet; результат не может быть оценен."]
        return lines + [""]

    source = sources[0]
    source_pages = document_pages(connection, source["id"])
    source_text = "\n".join(page["text"] for page in source_pages)
    target_package_ok = contains_package(source_text, profile["target_package"])
    source_evidence = find_evidence(
        source_pages, profile["source_pinout_terms"]
    )
    package_evidence = find_evidence(source_pages, profile["source_package_terms"])
    source_difference = find_evidence(
        source_pages, profile["source_difference_terms"]
    )
    lines += [
        f"- Datasheet исходника: `{source['relative_path']}` — {source['title']}.",
        f"- Корпус по извлеченному тексту: {'подтвержден' if target_package_ok else 'не удалось подтвердить'}; "
        f"целевая распиновка: `{profile['pinout']}`.",
    ]
    if source_evidence:
        lines.append(
            f"- Источник распиновки: стр. {source_evidence[0]} — «{source_evidence[1]}»."
        )
    if package_evidence:
        lines.append(
            f"- Источник корпуса: стр. {package_evidence[0]} — «{package_evidence[1]}»."
        )
    if source_difference:
        lines.append(
            f"- Datasheet исходника, параметр для сравнения: стр. {source_difference[0]} — "
            f"«{source_difference[1]}»."
        )

    if profile["candidate"] is None:
        lines += [
            f"- **Решение:** {profile['status']}",
            f"- Основание: {profile['risk']}",
        ]
        if profile["id"] == "ADL5542":
            titles = connection.execute(
                "SELECT title FROM documents WHERE status='ok'"
            )
            alternative = any(
                re.search(r"\bADL\s*5541\b", row["title"], re.IGNORECASE)
                for row in titles
            )
            lines.append(
                "- Проверка базы: "
                + (
                    "datasheet ADL5541 найден."
                    if alternative
                    else "datasheet ADL5541 полнотекстовым поиском не найден."
                )
            )
        return lines + [""]

    candidate = best_document(connection, profile["candidate_pattern"])
    if candidate is None:
        lines += [
            f"- **Решение:** {profile['status']} В базе нет datasheet кандидата "
            f"{profile['candidate']}.",
        ]
        return lines + [""]

    candidate_pages = document_pages(connection, candidate["id"])
    candidate_text = "\n".join(page["text"] for page in candidate_pages)
    package_ok = contains_package(candidate_text, profile["candidate_package"])
    candidate_evidence = find_evidence(candidate_pages, profile["candidate_pinout_terms"])
    difference_evidence = find_evidence(candidate_pages, profile["difference_terms"])
    candidate_package_evidence = find_evidence(
        candidate_pages, profile["candidate_package_terms"]
    )
    cap_terms = profile["candidate_cap_terms"]
    capacitor_evidence = find_evidence(candidate_pages, cap_terms) if cap_terms else None
    if (
        not target_package_ok
        or not package_ok
        or candidate_package_evidence is None
        or candidate_evidence is None
    ):
        lines += [
            f"- **Решение:** кандидат {profile['candidate']} найден, но совпадение корпуса "
            "или распиновки не подтверждено текстом datasheet; замена отклонена до ручной проверки."
        ]
        return lines + [""]

    lines += [
        f"- Кандидат: **{profile['candidate']}** (`{candidate['relative_path']}`), "
        f"корпусный фильтр пройден.",
        f"- Совпадение выводов: `{profile['pinout']}`; "
        f"{profile['status']}",
        f"- Отличия и обязательная проверка: {profile['difference']}",
        f"- Проверка платы: {profile['risk']}",
    ]
    if candidate_evidence:
        lines.append(
            f"- Datasheet кандидата, выводы/совместимость: стр. {candidate_evidence[0]} — "
            f"«{candidate_evidence[1]}»."
        )
    if candidate_package_evidence:
        lines.append(
            f"- Datasheet кандидата, корпус/исполнение: стр. "
            f"{candidate_package_evidence[0]} — «{candidate_package_evidence[1]}»."
        )
    if capacitor_evidence:
        lines.append(
            f"- Datasheet кандидата, требование к выходному конденсатору: стр. "
            f"{capacitor_evidence[0]} — «{capacitor_evidence[1]}»."
        )
    if difference_evidence:
        lines.append(
            f"- Datasheet кандидата, отличающийся параметр: стр. {difference_evidence[0]} — "
            f"«{difference_evidence[1]}»."
        )
    if len(sources) > 1:
        lines.append(f"- В базе также найдено datasheet исходной серии: {len(sources)}.")
    return lines + [""]


def citation_link(document: sqlite3.Row, page_number: int) -> str:
    path = document["relative_path"]
    return f"[{path}](datasheets/{path}), стр. {page_number}"


def summary_citations(connection: sqlite3.Connection, profile: dict) -> str:
    citations: list[str] = []
    sources = document_matches(connection, profile["target_pattern"])
    if not sources:
        return "исходный PDF не найден"
    source = sources[0]
    source_pages = document_pages(connection, source["id"])
    for terms in (
        profile["source_pinout_terms"],
        profile["source_package_terms"],
        profile["source_difference_terms"],
    ):
        evidence = find_evidence(source_pages, terms) if terms else None
        if evidence:
            citations.append(citation_link(source, evidence[0]))

    if profile["candidate"] and profile["candidate_pattern"]:
        candidate = best_document(connection, profile["candidate_pattern"])
        if candidate:
            candidate_pages = document_pages(connection, candidate["id"])
            for terms in (
                profile["candidate_pinout_terms"],
                profile["candidate_package_terms"],
                profile["difference_terms"],
            ):
                evidence = find_evidence(candidate_pages, terms) if terms else None
                if evidence:
                    citations.append(citation_link(candidate, evidence[0]))
    return "; ".join(dict.fromkeys(citations))


def summary_candidate(connection: sqlite3.Connection, profile: dict) -> str:
    if not profile["candidate"]:
        return "Не подтверждена в базе"
    candidate = best_document(connection, profile["candidate_pattern"])
    if not candidate:
        return "Не найден в базе"
    pages = document_pages(connection, candidate["id"])
    text = "\n".join(page["text"] for page in pages)
    if (
        contains_package(text, profile["candidate_package"])
        and find_evidence(pages, profile["candidate_package_terms"])
        and find_evidence(pages, profile["candidate_pinout_terms"])
    ):
        return profile["candidate"] + " (условно)"
    return profile["candidate"] + " (не подтвержден)"


def generate_report(database: Path, output: Path) -> None:
    with database_session(database) as connection:
        count = connection.execute(
            "SELECT COUNT(*) AS count FROM documents WHERE status='ok'"
        ).fetchone()["count"]
        failed = connection.execute(
            "SELECT COUNT(*) AS count FROM documents WHERE status='error'"
        ).fetchone()["count"]
        if count == 0:
            raise RuntimeError(f"Индекс пуст; сначала выполните `python main.py index`: {database}")
        report = [
            "# Подбор замен электронных компонентов",
            "",
            f"Создано: {utc_now()}",
            f"Проиндексировано PDF: {count}; ошибок извлечения: {failed}.",
            "",
            "## Метод",
            "",
            "PDF индексируются в SQLite: метаданные документов, текст по страницам и FTS5-поиск. "
            "Файлы идентифицируются SHA-256, поэтому неизмененные документы повторно не извлекаются. "
            "Для этого варианта задан каталог исходных компонентов и проверенных правил распиновки. "
            "Кандидат проходит автоматическую проверку наличия datasheet и корпусных сведений; "
            "распиновка подтверждается цитатой и заданным правилом для пары компонентов. "
            "Совпадение корпуса и распиновки само по себе не доказывает совместимость всей схемы.",
            "",
            "## Результаты",
            "",
            "### Таблица замен",
            "",
            "| Исходный компонент | Предложенная замена | Отличия / статус | Datasheet и страницы |",
            "| --- | --- | --- | --- |",
        ]
        for profile in PROFILES + [EXTRA_PROFILE]:
            report.append(
                f"| {profile['id']} | {summary_candidate(connection, profile)} | "
                f"{profile['table_difference']} | {summary_citations(connection, profile)} |"
            )
        report.extend(
            [
                "",
                "### Подробные основания",
                "",
            ]
        )
        for profile in PROFILES:
            report.extend(render_row(connection, profile))
        report.extend(["## Дополнительная позиция", ""])
        report.extend(render_row(connection, EXTRA_PROFILE))
        report.extend(
            [
                "## Надежность и ограничения",
                "",
                "- Надежно: имя файла и номер страницы сохраняются вместе с извлеченным текстом; "
                "все приведенные цитаты адресуют конкретный PDF и страницу.",
                "- Ограниченно надежно: распознавание зависит от текстового слоя PDF. Сканированные "
                "страницы и таблицы со сложной версткой требуют OCR/ручной проверки.",
                "- Правила совместимости фиксируют проверенные модели и распиновки для этого задания; "
                "они не заменяют расчет режима платы, проверку температур и проверку рекомендуемой "
                "обвязки производителя.",
                "- Отсутствие кандидата означает только отсутствие подтвержденной замены в этой базе, "
                "а не отсутствие совместимых деталей на рынке.",
                "",
            ]
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(report), encoding="utf-8")
    print(f"Отчет сохранен: {output}")


def run_search(database: Path, query: str, limit: int) -> None:
    with connect(database) as connection:
        matches = search_pages(connection, query, limit)
    if not matches:
        print(f"Совпадений нет: {query}")
        return
    for row in matches:
        snippet = re.sub(r"\s+", " ", row["text"]).strip()
        print(
            f"{row['relative_path']} | стр. {row['page_number']} | {row['title']}\n"
            f"  {snippet[:420]}"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Индексирование datasheet и поиск замен компонентов"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    index_parser = commands.add_parser("index", help="Извлечь текст PDF и обновить SQLite-индекс")
    index_parser.add_argument("--datasheets", type=Path, default=DEFAULT_DATASHEETS)
    index_parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE)
    index_parser.add_argument("--force", action="store_true", help="Переиндексировать все PDF")

    report_parser = commands.add_parser("report", help="Создать отчет по варианту")
    report_parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE)
    report_parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)

    run_parser = commands.add_parser("run", help="Проиндексировать базу и создать отчет")
    run_parser.add_argument("--datasheets", type=Path, default=DEFAULT_DATASHEETS)
    run_parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE)
    run_parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    run_parser.add_argument("--force", action="store_true")

    search_parser = commands.add_parser("search", help="Найти слова в PDF с указанием страницы")
    search_parser.add_argument("query")
    search_parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE)
    search_parser.add_argument("--limit", type=int, default=20)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command == "index":
        return 1 if run_index(args.datasheets, args.db, args.force) else 0
    if args.command == "report":
        generate_report(args.db, args.output)
        return 0
    if args.command == "run":
        errors = run_index(args.datasheets, args.db, args.force)
        generate_report(args.db, args.output)
        return 1 if errors else 0
    if args.command == "search":
        run_search(args.db, args.query, args.limit)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
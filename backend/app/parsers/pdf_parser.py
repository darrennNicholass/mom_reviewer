"""
pdf_parser.py
Parser dokumen Meeting Minutes (MoM) berformat PDF (hasil export Sign.com).

CATATAN PENTING (masih berlaku dari versi sebelumnya):
Kode ini ditulis ULANG DARI NOL berdasarkan spesifikasi yang sudah
dikonfirmasi user (lihat komentar tiap fungsi). Bagian yang ditandai
"ASUMSI" adalah tebakan format yang PALING MUNGKIN benar berdasarkan
deskripsi, tapi WAJIB divalidasi ulang terhadap PDF asli -- jangan
anggap final hanya karena logikanya sudah diperbaiki di sini.

PERUBAHAN (v3) -- FIX REGRESI merge_process_table_across_pages:
Versi v2 memperbaiki kasus tabel Meeting Process yang terpotong halaman
dengan flag `in_process_table` yang TETAP TRUE untuk SEMUA tabel 3-kolom
berikutnya sepanjang dokumen begitu tabel Meeting Process asli ketemu.
Ini TERLALU PERMISIF: tabel lain yang kebetulan 3 kolom (misal Attendance
List, atau blok teks non-tabel seperti Meeting Location yang salah
terdeteksi PyMuPDF sebagai tabel 3-kolom "palsu") ikut ter-anggap sebagai
lanjutan Meeting Process, dan isinya ikut ter-concat ke data Meeting
Process -- menghasilkan teks acak/tercampur.

FIX v3: tambah DUA syarat sebelum tabel dianggap "lanjutan" tabel proses
sebelumnya (bukan cuma "3 kolom berikutnya di list"):
  1. Tabel itu ada di HALAMAN yang PERSIS halaman tabel sebelumnya + 1
     (bukan cuma "muncul belakangan di list all_tables").
  2. Kolom pertama BARIS PERTAMA tabel itu KOSONG -- indikasi kuat baris
     itu memang kelanjutan baris terakhir dari tabel sebelumnya (baris
     proses baru harusnya punya nomor urut di kolom pertama).
Kedua syarat ini WAJIB terpenuhi bersamaan (AND), bukan salah satu saja.

Konsekuensi teknis: `extract_text_and_tables` sekarang menyimpan nomor
halaman per tabel (sebelumnya info ini hilang karena semua tabel dari
semua halaman di-flatten jadi 1 list `all_tables` tanpa konteks posisi).
Tipe return `all_tables` berubah dari `List[List[List[str]]]` menjadi
`List[Tuple[int, List[List[str]]]]` -- setiap elemen sekarang berisi
(nomor_halaman, isi_tabel). Semua tempat yang sebelumnya mengiterasi
`all_tables` langsung sebagai list-of-tabel sudah disesuaikan di bawah.
"""
import re
from collections import Counter
from typing import List, Tuple, Optional, Dict
import fitz  # PyMuPDF
from .schema import (
    ParsedMoM, DocumentHeader, Abstract, AttendanceList, AttendanceEntry,
    MeetingLocation, MeetingCountdown, MeetingProcess, ProcessEntry,
    SpeakerTurn, MeetingResult, SignatureEntry, SignatureBlock,
)
# ---------------------------------------------------------------------------
# KONSTANTA
# ---------------------------------------------------------------------------
SECTION_HEADINGS = [
    "1. Attendance List",
    "2. Meeting Location",
    "3. Meeting Countdown",
    "4. Meeting Process",
    "5. Meeting Result",
]
SIGNATURE_BLOCK_MARKER = "We, the signature bearers"
# Urutan hierarki role AIESEC dari PALING SENIOR ke PALING JUNIOR.
# Dikonfirmasi langsung oleh user. Dipakai untuk menentukan siapa yang
# "seharusnya" jadi penandatangan posisi KIRI (anggota AIESEC dengan role
# tertinggi yang hadir di Attendance List, selain External Representative).
ROLE_RANK_ORDER = [
    "local committee",     # rank 0 -- paling senior
    "team leader",         # rank 1
    "manager",              # rank 2
    "staff",                # rank 3
    "organizing committee", # rank 4 -- paling junior
]
_UNUSUAL_WHITESPACE = re.compile(r"[\u00a0\u200b\u200c\u200d\ufeff]")
NOISE_PATTERNS = [
    re.compile(r"Sign\.com Document ID", re.IGNORECASE),
    re.compile(r"^\s*Page\s+\d+\s*(of\s*\d+)?\s*$", re.IGNORECASE),
    re.compile(r"^\s*\d+\s*$"),
]
# ---------------------------------------------------------------------------
# STEP A -- EKSTRAKSI MENTAH + FILTER NOISE
# ---------------------------------------------------------------------------
def _normalize_whitespace(text: str) -> str:
    return _UNUSUAL_WHITESPACE.sub(" ", text)
def _is_noise(text: str) -> bool:
    text = text.strip()
    if not text:
        return True
    return any(p.search(text) for p in NOISE_PATTERNS)
def _remove_repeated_breadcrumb(pages_text: List[str]) -> List[str]:
    if len(pages_text) < 2:
        return pages_text
    first_lines = [p.split("\n", 1)[0].strip() for p in pages_text if p.strip()]
    if not first_lines:
        return pages_text
    most_common_line, freq = Counter(first_lines).most_common(1)[0]
    if freq < max(2, len(pages_text) // 2):
        return pages_text
    cleaned = []
    for p in pages_text:
        lines = p.split("\n")
        if lines and lines[0].strip() == most_common_line:
            lines = lines[1:]
        cleaned.append("\n".join(lines))
    return cleaned
def extract_text_and_tables(doc: "fitz.Document") -> Tuple[List[str], List[Tuple[int, List[List[str]]]]]:
    """
    PERUBAHAN v3: `all_tables` sekarang berisi tuple (page_num, table)
    per tabel, BUKAN cuma `table` mentah -- supaya
    `merge_process_table_across_pages` bisa mengecek kedekatan halaman
    antar tabel, bukan cuma urutan kemunculannya di list.
    """
    pages_text: List[str] = []
    all_tables: List[Tuple[int, List[List[str]]]] = []
    for page_num, page in enumerate(doc):
        table_finder = page.find_tables()
        table_bboxes = [fitz.Rect(t.bbox) for t in table_finder.tables]
        for t in table_finder.tables:
            all_tables.append((page_num, t.extract()))
        blocks = page.get_text("blocks")
        kept_lines = []
        for b in blocks:
            bbox = fitz.Rect(b[:4])
            text = b[4]
            if any(bbox.intersects(tb) for tb in table_bboxes):
                continue
            for line in text.split("\n"):
                line = _normalize_whitespace(line)
                if not _is_noise(line):
                    kept_lines.append(line)
        pages_text.append("\n".join(kept_lines))
    return _remove_repeated_breadcrumb(pages_text), all_tables
# ---------------------------------------------------------------------------
# STEP B -- SPLIT SECTION
# ---------------------------------------------------------------------------
def _fuzzy_phrase_pattern(phrase: str) -> str:
    words = phrase.split()
    return r"\s+".join(re.escape(w) for w in words)
def split_sections(full_text: str) -> dict:
    positions = []
    for heading in SECTION_HEADINGS:
        pattern = _fuzzy_phrase_pattern(heading)
        match = re.search(pattern, full_text, re.IGNORECASE)
        if match:
            positions.append((match.start(), match.end(), heading))
    positions.sort(key=lambda x: x[0])
    header_abstract_text = full_text[: positions[0][0]] if positions else full_text
    sections = {"_header_abstract": header_abstract_text}
    for i, (start, match_end, heading) in enumerate(positions):
        next_start = positions[i + 1][0] if i + 1 < len(positions) else len(full_text)
        section_text = full_text[match_end: next_start]
        if heading == "5. Meeting Result":
            sig_pattern = _fuzzy_phrase_pattern(SIGNATURE_BLOCK_MARKER)
            sig_match = re.search(sig_pattern, section_text, re.IGNORECASE)
            if sig_match:
                section_text = section_text[: sig_match.start()]
        sections[heading] = section_text.strip()
    return sections
# ---------------------------------------------------------------------------
# STEP C -- PARSER PER SECTION
# ---------------------------------------------------------------------------
def parse_header_and_abstract(text: str) -> Tuple[DocumentHeader, Abstract]:
    """
    FIX BUG (penting): versi lama menebak isi tiap baris satu-per-satu
    ("kalau field X belum keisi, baris ini PASTI field X"). Ini gagal
    kalau judul rapat wrap ke lebih dari 1 baris -- sisa kata dari judul
    (misal kata "Meeting" doang di baris ke-2) malah ke-anggap sebagai
    ORGANIZATION, bukan bagian dari judul. Ini penyebab nyata kasus field
    'Organisasi' kebaca ngaco (bukan murni halusinasi LLM, tapi data yang
    memang salah sejak parsing).
    FIX: potong teks berdasarkan 3 LABEL ANCHOR yang selalu ada di format
    ini ("MINUTES OF MEETING", "Recorded by:", "Abstract"), baru parse
    ISI TIAP SEGMEN secara terpisah -- jauh lebih robust terhadap judul
    yang wrap ke banyak baris.
    """
    header = DocumentHeader()
    abstract = Abstract()
    label_pattern = re.compile(
        r"(minutes\s+of\s+meeting|recorded\s+by\s*:?|abstract)",
        re.IGNORECASE,
    )
    matches = list(label_pattern.finditer(text))
    if not matches:
        # Fallback kalau label sama sekali tidak ketemu.
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        if lines:
            header.meeting_title = lines[0]
            abstract.meeting_name = lines[0]
        return header, abstract
    # Segmen SEBELUM label pertama = judul rapat (gabungkan semua baris,
    # supaya judul yang wrap ke banyak baris tetap utuh jadi 1 string).
    title_segment = text[: matches[0].start()].strip()
    header.meeting_title = " ".join(title_segment.split())
    abstract.meeting_name = header.meeting_title
    for i, m in enumerate(matches):
        label = m.group(1).lower().replace(" ", "")
        seg_start = m.end()
        seg_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        segment = text[seg_start:seg_end].strip()
        if "minutesofmeeting" in label:
            header.document_label = "MINUTES OF MEETING"
        elif label.startswith("recordedby"):
            header.recorded_by = " ".join(segment.split())
        elif label == "abstract":
            abstract_lines = [l.strip() for l in segment.split("\n") if l.strip()]
            for line in abstract_lines:
                if "@" in line:
                    abstract.email = line
                elif re.search(r"\b\d{4}\b", line) and not abstract.date:
                    abstract.date = line
                elif not abstract.organization:
                    abstract.organization = line
    return header, abstract
def parse_attendance_table(raw_rows: List[List[str]]) -> AttendanceList:
    """
    FIX BUG: kalau nama atau title/functional seseorang wrap ke lebih
    dari 1 baris fisik di PDF (nama lengkap dan jabatan panjang
    dapat terpecah menjadi beberapa baris), PyMuPDF's find_tables()
    kadang mendeteksi ini sebagai BEBERAPA BARIS TABEL TERPISAH, bukan
    1 baris utuh dengan sel yang berisi newline internal. Versi lama
    tidak punya logika merge sama sekali untuk kasus ini (beda dengan
    merge_process_table_across_pages yang sudah menangani hal serupa),
    sehingga fragmen nama/title itu masing-masing jadi ENTRI ATTENDANCE
    SENDIRI-SENDIRI yang tidak lengkap (nama tanpa role/presence).

    FIX: baris yang kolom PRESENCE-nya (kolom terakhir) KOSONG, padahal
    ada entri sebelumnya yang sudah tercatat, dianggap KELANJUTAN baris
    sebelumnya (indikasi kuat: baris attendance yang sah selalu punya
    presence terisi) -- nama & title-nya digabung ke entri terakhir,
    bukan dibuat entri baru.
    """
    result = AttendanceList()
    if not raw_rows:
        return result
    for row in raw_rows[1:]:
        row = [c.strip() if c else "" for c in row]
        if len(row) < 3 or not any(row):
            continue
        presence = row[2]
        is_continuation = presence == "" and result.entries and (row[0] or row[1])
        if is_continuation:
            prev = result.entries[-1]
            if row[0]:
                prev.name = (prev.name + " " + row[0]).strip()
            if row[1]:
                prev.title_functional = (prev.title_functional + " " + row[1]).strip()
            continue
        result.entries.append(AttendanceEntry(
            name=row[0], title_functional=row[1], presence=presence,
        ))
    return result
def parse_key_value_section(text: str, keys: List[str]) -> dict:
    result = {k: "" for k in keys}
    key_patterns = {k: _fuzzy_phrase_pattern(k) for k in keys}
    for key in keys:
        other_patterns = [key_patterns[k] for k in keys if k != key]
        lookahead = f"(?:{'|'.join(other_patterns)})" if other_patterns else None
        stop_pattern = f"(?={lookahead}|\\Z)" if lookahead else r"\Z"
        pattern = rf"{key_patterns[key]}\s*:?\s*(.*?){stop_pattern}"
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            value = match.group(1).strip()
            value = re.sub(r"^:\s*", "", value)
            value = " ".join(value.split())
            result[key] = value
    return result
def parse_meeting_location(text: str) -> MeetingLocation:
    kv = parse_key_value_section(text, ["Building", "Conference Room", "Conference Line", "Web Address"])
    return MeetingLocation(
        building=kv["Building"],
        conference_room=kv["Conference Room"],
        conference_line=kv["Conference Line"],
        web_address=kv["Web Address"],
    )
def parse_meeting_countdown(text: str) -> MeetingCountdown:
    keys = ["Meeting Schedule Start", "Meeting Schedule End"]
    kv = parse_key_value_section(text, keys)
    day_date = ""
    for line in (l.strip() for l in text.split("\n") if l.strip()):
        if any(re.match(rf"^{_fuzzy_phrase_pattern(k)}\s*:?", line, re.IGNORECASE) for k in keys):
            continue
        day_date = line
        break
    return MeetingCountdown(
        day_date=day_date,
        start_time=kv["Meeting Schedule Start"],
        end_time=kv["Meeting Schedule End"],
    )
def merge_process_table_across_pages(all_tables: List[Tuple[int, List[List[str]]]]) -> List[List[str]]:
    """
    Gabungkan tabel Meeting Process yang terpotong antar halaman TANPA
    header berulang.

    FIX BUG v2 (sudah ada sebelumnya): PyMuPDF mendeteksi tabel yang
    terpotong halaman sebagai OBJEK TABEL TERPISAH, dan fragmen di halaman
    berikutnya TIDAK PUNYA baris header sama sekali -- baris pertamanya
    langsung berisi DATA (kelanjutan baris terakhir dari fragmen
    sebelumnya).

    FIX BUG v3 (perbaikan sekarang): versi v2 menganggap tabel "lanjutan"
    hanya berdasarkan "3 kolom berikutnya di urutan list", tanpa cek
    apa pun soal HALAMAN atau ISI baris pertamanya -- ini menyebabkan
    tabel-tabel TIDAK BERKAITAN yang kebetulan 3 kolom (misal Attendance
    List, atau blok teks non-tabel yang salah terdeteksi PyMuPDF sebagai
    tabel 3-kolom "palsu") ikut ter-anggap lanjutan, dan isinya ikut
    ter-concat -- menghasilkan teks acak/tercampur.

    Sekarang sebuah tabel HANYA dianggap "lanjutan" tabel proses
    sebelumnya kalau KEDUA syarat berikut terpenuhi BERSAMAAN:
      1. Halamannya PERSIS halaman tabel sebelumnya + 1 (bukan cuma
         "muncul belakangan di list").
      2. Kolom pertama BARIS PERTAMA tabel itu KOSONG -- indikasi kuat
         baris itu memang kelanjutan baris terakhir sebelumnya (baris
         proses baru yang sah punya nomor urut di kolom pertama, jadi
         TIDAK akan kosong).
    Kalau salah satu syarat gagal, tabel itu TIDAK digabung -- flag
    "sedang di tabel proses" direset, supaya tabel-tabel setelahnya juga
    tidak ikut ke-anggap lanjutan secara keliru.
    """
    merged: List[List[str]] = []
    last_accepted_page: Optional[int] = None
    for page_num, table in all_tables:
        if not table:
            continue
        header_row = table[0]
        is_header = (
            len(header_row) == 3
            and re.search(r"no\.?$", header_row[0].strip(), re.IGNORECASE)
        )
        is_continuation = (
            last_accepted_page is not None
            and page_num == last_accepted_page + 1
            and len(header_row) == 3
            and header_row[0].strip() == ""
        )
        if is_header:
            rows = table[1:]
            last_accepted_page = page_num
        elif is_continuation:
            rows = table
            last_accepted_page = page_num
        else:
            # Bukan header baru dan bukan lanjutan yang valid -> reset,
            # supaya tabel-tabel berikutnya tidak ikut ke-anggap lanjutan
            # dari tabel proses yang sudah lama berlalu.
            last_accepted_page = None
            continue
        for row in rows:
            row = [c.strip() if c else "" for c in row]
            if len(row) < 3 or not any(row):
                continue
            if row[0] == "" and merged:
                merged[-1][2] = (merged[-1][2] + "\n" + row[2]).strip()
                if row[1]:
                    merged[-1][1] = (merged[-1][1] + "\n" + row[1]).strip()
            else:
                merged.append(row)
    return merged
def parse_speaker_turns(details_text: str) -> List[SpeakerTurn]:
    turns: List[SpeakerTurn] = []
    bullet_pattern = re.compile(r"^[\-•\u2022●]\s*(.+)")
    speaker_pattern = re.compile(r"^Speaker\s*:\s*(.+)", re.IGNORECASE)
    current: "SpeakerTurn | None" = None
    for line in details_text.split("\n"):
        line = _normalize_whitespace(line).strip()
        if not line:
            continue
        speaker_match = speaker_pattern.match(line)
        bullet_match = bullet_pattern.match(line)
        if speaker_match:
            current = SpeakerTurn(speaker=speaker_match.group(1).strip())
            turns.append(current)
        elif bullet_match and current:
            current.points.append(bullet_match.group(1).strip())
        elif current and not current.points:
            current.speaker += " " + line
        elif current:
            current.points[-1] += " " + line
    return turns
def parse_meeting_process(merged_rows: List[List[str]]) -> MeetingProcess:
    process = MeetingProcess()
    for no, agenda, details in merged_rows:
        entry = ProcessEntry(no=no, agenda=agenda)
        entry.speaker_turns = parse_speaker_turns(details)
        process.entries.append(entry)
    return process
def parse_meeting_result(text: str) -> MeetingResult:
    result = MeetingResult()
    numbered_pattern = re.compile(r"^\s*\d+\.\s*(.+)")
    intro_lines = []
    started = False
    for line in (l.strip() for l in text.split("\n") if l.strip()):
        match = numbered_pattern.match(line)
        if match:
            started = True
            result.points.append(match.group(1).strip())
        elif not started:
            intro_lines.append(line)
        elif result.points:
            result.points[-1] += " " + line
    result.intro = " ".join(intro_lines).strip()
    return result
# ---------------------------------------------------------------------------
# STEP D -- SIGNATURE BLOCK (posisi kiri/tengah/kanan, berbasis koordinat X)
# ---------------------------------------------------------------------------
def parse_signature_statement(full_text: str) -> Tuple[str, str]:
    """
    Ekstrak kalimat lengkap "We, the signature bearers, proclaim that ...
    has happened on <tanggal>, in <lokasi>" dari teks penuh, plus lokasi
    yang disebut di situ (bagian setelah kata "in" terakhir).

    FIX BUG v3.1 (lanjutan dari fix titik-pertama sebelumnya): berhenti
    HANYA di "titik pertama setelah marker" ternyata bisa GAGAL TOTAL
    kalau di dokumen tertentu titik itu tidak ke-ekstrak bersih oleh
    PyMuPDF (misal karakternya hilang/kepotong saat parsing teks) --
    hasilnya regex tidak nemu titik sama sekali dalam batas wajar, dan
    fungsi ini pulang dengan string kosong padahal kalimatnya sebenarnya
    ADA dan BENAR di dokumen.

    FIX: sekarang dipakai 3 kandidat penanda "akhir kalimat" sekaligus --
    (a) titik pertama, (b) baris kosong ganda, (c) awal teks placeholder
    gambar "[insert ..." yang SELALU muncul tepat setelah kalimat ini di
    template dokumen ini -- lalu dipilih mana pun yang PALING AWAL
    muncul. Kalau ketiganya sama sekali tidak ketemu, dibatasi jendela
    pencarian ke MAX_WINDOW karakter sebagai jaring pengaman terakhir,
    supaya tetap ada hasil (bukan gagal total kosong) dan tetap tidak
    "kebablasan" menangkap sampai signature block seperti bug sebelumnya.
    """
    MAX_WINDOW = 400
    marker_pattern = _fuzzy_phrase_pattern(SIGNATURE_BLOCK_MARKER)
    marker_match = re.search(marker_pattern, full_text, re.IGNORECASE)
    if not marker_match:
        return "", ""
    window = full_text[marker_match.start(): marker_match.start() + MAX_WINDOW]
    cut_points = []
    period_idx = window.find(".")
    if period_idx != -1:
        cut_points.append(period_idx + 1)
    blank_match = re.search(r"\n\s*\n", window)
    if blank_match:
        cut_points.append(blank_match.start())
    placeholder_match = re.search(r"\[\s*insert", window, re.IGNORECASE)
    if placeholder_match:
        cut_points.append(placeholder_match.start())
    end = min(cut_points) if cut_points else len(window)
    statement = " ".join(window[:end].split())
    loc_match = re.search(r",?\s*in\s+([^,\.]+?)\s*\.?\s*$", statement, re.IGNORECASE)
    stated_location = loc_match.group(1).strip() if loc_match else ""
    return statement, stated_location
def _find_signature_page_and_y(doc: "fitz.Document") -> Optional[Tuple[int, float]]:
    """Cari halaman & posisi Y (bawah) tempat kalimat signature statement
    berada, supaya kita tahu area di BAWAH kalimat itu adalah signature
    block (tempat nama-nama penandatangan berada)."""
    marker_pattern = _fuzzy_phrase_pattern(SIGNATURE_BLOCK_MARKER)
    for page_num, page in enumerate(doc):
        blocks = page.get_text("blocks")
        for b in blocks:
            x0, y0, x1, y1, text = b[0], b[1], b[2], b[3], b[4]
            if re.search(marker_pattern, text, re.IGNORECASE):
                return page_num, y1
    return None
def _cluster_columns(x_positions: List[float], max_columns: int = 3) -> List[float]:
    """
    Cari threshold pemisah kolom secara OTOMATIS dari celah/gap terbesar
    di antara posisi X yang ada -- BUKAN angka x0 yang di-hardcode, supaya
    tetap jalan walau posisi kolom geser dikit di dokumen lain.
    """
    xs = sorted(set(x_positions))
    if len(xs) <= 1:
        return []
    gaps = [(xs[i + 1] - xs[i], xs[i], xs[i + 1]) for i in range(len(xs) - 1)]
    gaps.sort(key=lambda g: -g[0])
    chosen = sorted(gaps[: max_columns - 1], key=lambda g: g[1])
    thresholds = [(g[1] + g[2]) / 2 for g in chosen]
    return thresholds
def parse_signature_block(doc: "fitz.Document") -> Optional[SignatureBlock]:
    """
    Parsing Signature Block berbasis koordinat kata (word-level), karena
    posisinya berbentuk KOLOM (kiri/tengah/kanan) -- extractor teks biasa
    (get_text('blocks')) membuang informasi posisi horizontal ini.
    Strategi:
    1. Cari halaman & posisi Y tempat kalimat signature statement berada.
    2. Ambil semua KATA (bukan blok) di BAWAH posisi Y itu.
    3. Kelompokkan kata-kata itu jadi maksimal 3 kolom berdasarkan celah
       posisi X terbesar (bukan threshold tetap).
    4. Dalam tiap kolom, urutkan kata berdasarkan Y lalu X, kelompokkan
       jadi baris. Baris PERTAMA = nama, baris SETELAHNYA = role.
    """
    loc = _find_signature_page_and_y(doc)
    if loc is None:
        return None
    page_num, y_start = loc
    page = doc[page_num]
    words = page.get_text("words")  # (x0, y0, x1, y1, word, block_no, line_no, word_no)
    sig_words = [w for w in words if w[1] > y_start + 2]
    # Kalau sisa kata di halaman ini terlalu sedikit, kemungkinan signature
    # block lanjut ke halaman berikutnya.
    if len(sig_words) < 3 and page_num + 1 < len(doc):
        sig_words += doc[page_num + 1].get_text("words")
    if not sig_words:
        return None
    x_positions = [w[0] for w in sig_words]
    thresholds = _cluster_columns(x_positions, max_columns=3)
    def column_index(x0: float) -> int:
        idx = 0
        for t in thresholds:
            if x0 > t:
                idx += 1
        return idx
    columns: Dict[int, List[Tuple[float, float, str]]] = {0: [], 1: [], 2: []}
    for w in sig_words:
        x0, y0, word_text = w[0], w[1], w[4]
        col = column_index(x0)
        columns.setdefault(col, []).append((y0, x0, word_text))
    position_labels = ["left", "middle", "right"]
    entries: List[SignatureEntry] = []
    for col_idx in sorted(columns.keys()):
        col_words = columns[col_idx]
        if not col_words:
            continue
        col_words.sort(key=lambda t: (round(t[0] / 4), t[1]))
        lines: List[str] = []
        current_y_bucket = None
        current_line: List[Tuple[float, str]] = []
        for y0, x0, word_text in col_words:
            y_bucket = round(y0 / 4)
            if current_y_bucket is None or y_bucket == current_y_bucket:
                current_line.append((x0, word_text))
                current_y_bucket = y_bucket
            else:
                current_line.sort(key=lambda t: t[0])
                lines.append(" ".join(w for _, w in current_line))
                current_line = [(x0, word_text)]
                current_y_bucket = y_bucket
        if current_line:
            current_line.sort(key=lambda t: t[0])
            lines.append(" ".join(w for _, w in current_line))
        name = lines[0].strip() if lines else ""
        role = " ".join(lines[1:]).strip() if len(lines) > 1 else ""
        label = position_labels[col_idx] if col_idx < len(position_labels) else f"col{col_idx}"
        entries.append(SignatureEntry(position=label, name=name, role=role))
    return SignatureBlock(entries=entries)
# ---------------------------------------------------------------------------
# STEP E -- DETEKSI FOTO DOKUMENTASI
# ---------------------------------------------------------------------------
def detect_photo_documentation(doc: "fitz.Document", min_dimension: int = 150) -> bool:
    """
    Cek apakah ada gambar ter-embed di PDF dengan ukuran signifikan
    (bukan logo/watermark kecil). min_dimension dalam pixel asli gambar.
    """
    for page in doc:
        for img in page.get_images(full=True):
            xref = img[0]
            try:
                base_image = doc.extract_image(xref)
            except Exception:
                continue
            width = base_image.get("width", 0)
            height = base_image.get("height", 0)
            if width >= min_dimension and height >= min_dimension:
                return True
    return False
# ---------------------------------------------------------------------------
# ENTRYPOINT
# ---------------------------------------------------------------------------
def parse_mom_pdf(pdf_path: str) -> ParsedMoM:
    parsed = ParsedMoM(source_file=pdf_path)
    doc = fitz.open(pdf_path)
    pages_text, all_tables = extract_text_and_tables(doc)
    full_text = "\n".join(pages_text)
    sections = split_sections(full_text)
    header, abstract = parse_header_and_abstract(sections.get("_header_abstract", ""))
    parsed.header, parsed.abstract = header, abstract
    if not header.meeting_title:
        parsed.warnings.append("Header: meeting_title tidak terbaca")
    if not abstract.date:
        parsed.warnings.append("Abstract: date tidak terbaca")
    attendance = AttendanceList()
    # PERUBAHAN v3: all_tables sekarang berisi tuple (page_num, table),
    # jadi loop ini di-unpack sesuai format baru.
    for _page_num, table in all_tables:
        if table and len(table[0]) >= 3 and re.search(r"name", table[0][0], re.IGNORECASE):
            attendance = parse_attendance_table(table)
            break
    parsed.attendance_list = attendance
    if not attendance.entries:
        parsed.warnings.append("Attendance List: tidak ada entri terbaca")
    parsed.meeting_location = parse_meeting_location(sections.get("2. Meeting Location", ""))
    if not parsed.meeting_location.building:
        parsed.warnings.append("Meeting Location: field 'Building' kosong")
    parsed.meeting_countdown = parse_meeting_countdown(sections.get("3. Meeting Countdown", ""))
    if not parsed.meeting_countdown.day_date:
        parsed.warnings.append("Meeting Countdown: 'day_date' kosong")
    merged_rows = merge_process_table_across_pages(all_tables)
    parsed.meeting_process = parse_meeting_process(merged_rows)
    if not parsed.meeting_process.entries:
        parsed.warnings.append("Meeting Process: tidak ada agenda terbaca")
    parsed.meeting_result = parse_meeting_result(sections.get("5. Meeting Result", ""))
    if not parsed.meeting_result.points:
        parsed.warnings.append("Meeting Result: tidak ada poin keputusan terbaca")
    # --- Signature Block & deteksi foto -- keduanya BUTUH doc masih
    # terbuka (butuh akses langsung ke page/image dari fitz), jadi harus
    # dipanggil SEBELUM doc.close() di bawah.
    statement, stated_location = parse_signature_statement(full_text)
    signature_block = parse_signature_block(doc)
    if signature_block is not None:
        signature_block.location_statement = statement
        signature_block.stated_location = stated_location
    parsed.signature_block = signature_block
    if signature_block is None or not signature_block.entries:
        parsed.warnings.append("Signature Block: tidak ada penandatangan terbaca")
    parsed.has_photo_documentation = detect_photo_documentation(doc)
    if not parsed.has_photo_documentation:
        parsed.warnings.append("Photo Documentation: tidak ditemukan foto ter-embed di PDF")
    doc.close()
    return parsed
if __name__ == "__main__":
    import sys
    import json
    from dataclasses import asdict
    if len(sys.argv) < 2:
        print("Usage: python pdf_parser.py <path_to_pdf>")
        sys.exit(1)
    result = parse_mom_pdf(sys.argv[1])
    print(json.dumps(asdict(result), indent=2, ensure_ascii=False))

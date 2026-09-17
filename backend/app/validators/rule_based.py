"""
rule_based.py
Rule-Based Validator untuk dokumen MoM yang sudah diparsing (ParsedMoM).
Tujuan: cek aturan-aturan yang bisa dipastikan benar/salah TANPA AI.

Rule yang diimplementasikan:
  1. Konsistensi hari vs tanggal di Meeting Countdown (pakai datetime)
  2. Tiap agenda di Meeting Process punya minimal 1 bullet point
  3. Meeting Result punya PERSIS 3 poin keputusan
  4. Section wajib ada isinya
  5. [BARU] Foto dokumentasi ada di dalam PDF
  6. [BARU] Signature Block: posisi kiri = anggota AIESEC dengan role
     tertinggi (selain External Representative) yang hadir di Attendance
     List; posisi kanan = harus External Representative & namanya cocok
     dengan Attendance List
  7. [BARU] Lokasi di kalimat pernyataan Signature Block harus cocok
     dengan Meeting Location (Conference Room / Conference Line)
  8. [BARU] Meeting Location harus terisi konsisten: HANYA Building +
     Conference Room (rapat offline) ATAU HANYA Conference Line +
     Web Address (rapat online) -- tidak boleh campur atau kosong semua
"""
import re
from datetime import datetime
from typing import List, Optional
from ..parsers.schema import ParsedMoM, AttendanceEntry
from .schema import ValidationIssue

WEEKDAYS = [
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
]

_DATE_PATTERN = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})"
)
_WEEKDAY_PATTERN = re.compile(r"\b(" + "|".join(WEEKDAYS) + r")\b", re.IGNORECASE)

# Urutan hierarki role AIESEC dari PALING SENIOR (index 0) ke PALING
# JUNIOR. Dikonfirmasi langsung oleh user -- dipakai untuk menentukan
# siapa yang "seharusnya" jadi penandatangan posisi KIRI.
ROLE_RANK_ORDER = [
    "local committee",
    "team leader",
    "manager",
    "staff",
    "organizing committee",
]

EXTERNAL_REP_KEYWORD = "external representative"


def _extract_stated_weekday(text: str) -> Optional[str]:
    match = _WEEKDAY_PATTERN.search(text)
    return match.group(1).capitalize() if match else None


def _extract_date(text: str) -> Optional[datetime]:
    match = _DATE_PATTERN.search(text)
    if not match:
        return None
    day, month_name, year = match.groups()
    try:
        return datetime.strptime(f"{day} {month_name} {year}", "%d %B %Y")
    except ValueError:
        return None


def _is_filled(value: str) -> bool:
    """Anggap '-' atau string kosong/whitespace sebagai KOSONG."""
    return bool(value and value.strip() and value.strip() != "-")


def _role_rank(role_text: str) -> Optional[int]:
    """Return index rank (0=paling senior) kalau role cocok salah satu
    prefix yang dikenal, None kalau tidak dikenali."""
    role_lower = role_text.lower()
    for i, prefix in enumerate(ROLE_RANK_ORDER):
        if prefix in role_lower:
            return i
    return None


def _names_match(name_a: str, name_b: str) -> bool:
    """Bandingkan 2 nama secara longgar: case-insensitive, spasi
    dirapikan, salah satu boleh substring dari yang lain (untuk
    mengakomodasi variasi gelar/singkatan kecil)."""
    a = " ".join(name_a.lower().split())
    b = " ".join(name_b.lower().split())
    if not a or not b:
        return False
    return a == b or a in b or b in a


# ---------------------------------------------------------------------------
# RULE 1: Konsistensi hari vs tanggal
# ---------------------------------------------------------------------------
def check_day_date_consistency(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    if parsed.meeting_countdown is None:
        return issues
    day_date_text = parsed.meeting_countdown.day_date
    if not day_date_text:
        issues.append(ValidationIssue(
            section="Meeting Countdown",
            severity="warning",
            message="Field 'Day+Date' kosong, tidak bisa dicek konsistensi hari-tanggal.",
        ))
        return issues
    stated_weekday = _extract_stated_weekday(day_date_text)
    parsed_date = _extract_date(day_date_text)
    if stated_weekday is None:
        issues.append(ValidationIssue(
            section="Meeting Countdown",
            severity="warning",
            message=f"Tidak menemukan nama hari di teks: '{day_date_text}'.",
        ))
    if parsed_date is None:
        issues.append(ValidationIssue(
            section="Meeting Countdown",
            severity="warning",
            message=f"Tidak menemukan format tanggal yang bisa dibaca di teks: '{day_date_text}'.",
        ))
    if stated_weekday and parsed_date:
        actual_weekday = parsed_date.strftime("%A")
        if actual_weekday != stated_weekday:
            issues.append(ValidationIssue(
                section="Meeting Countdown",
                severity="error",
                message=(
                    f"Hari tidak konsisten dengan tanggal: tertulis '{stated_weekday}', "
                    f"tapi {parsed_date.strftime('%d %B %Y')} sebenarnya jatuh hari '{actual_weekday}'."
                ),
            ))
    return issues


# ---------------------------------------------------------------------------
# RULE 2: Tiap agenda punya bullet
# ---------------------------------------------------------------------------
def check_meeting_process_bullets(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    if parsed.meeting_process is None:
        return issues
    for entry in parsed.meeting_process.entries:
        total_points = sum(len(turn.points) for turn in entry.speaker_turns)
        if total_points == 0:
            agenda_label = entry.agenda.strip() or f"No. {entry.no}"
            issues.append(ValidationIssue(
                section="Meeting Process",
                severity="warning",
                message=f"Agenda '{agenda_label}' tidak punya bullet point sama sekali.",
            ))
    return issues


# ---------------------------------------------------------------------------
# RULE 3: Meeting Result harus PERSIS 3 poin
# ---------------------------------------------------------------------------
def check_meeting_result_points(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    if parsed.meeting_result is None or not parsed.meeting_result.points:
        issues.append(ValidationIssue(
            section="Meeting Result",
            severity="warning",
            message="Tidak ada poin keputusan bernomor yang terbaca di Meeting Result.",
        ))
        return issues
    count = len(parsed.meeting_result.points)
    if count < 3:
        issues.append(ValidationIssue(
            section="Meeting Result",
            severity="warning",
            message=f"Meeting Result seharusnya punya PERSIS 3 poin keputusan, tapi ditemukan {count} poin.",
        ))
    return issues


# ---------------------------------------------------------------------------
# RULE 4: Section wajib ada isinya
# ---------------------------------------------------------------------------
def check_required_sections(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    required = {
        "Header": parsed.header,
        "Abstract": parsed.abstract,
        "Attendance List": parsed.attendance_list,
        "Meeting Location": parsed.meeting_location,
        "Meeting Countdown": parsed.meeting_countdown,
        "Meeting Process": parsed.meeting_process,
        "Meeting Result": parsed.meeting_result,
    }
    for section_name, value in required.items():
        if value is None:
            issues.append(ValidationIssue(
                section=section_name,
                severity="error",
                message=f"Section '{section_name}' tidak ditemukan sama sekali di dokumen.",
            ))
    if parsed.attendance_list is not None and not parsed.attendance_list.entries:
        issues.append(ValidationIssue(
            section="Attendance List",
            severity="warning",
            message="Attendance List tidak punya satu pun peserta terdaftar.",
        ))
    if parsed.meeting_process is not None and not parsed.meeting_process.entries:
        issues.append(ValidationIssue(
            section="Meeting Process",
            severity="warning",
            message="Meeting Process tidak punya satu pun agenda.",
        ))
    return issues


# ---------------------------------------------------------------------------
# RULE 5 [BARU]: Foto dokumentasi harus ada
# ---------------------------------------------------------------------------
def check_photo_documentation(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    if not parsed.has_photo_documentation:
        issues.append(ValidationIssue(
            section="Photo Documentation",
            severity="warning",
            message="Tidak ditemukan foto dokumentasi (gambar ter-embed berukuran signifikan) di dalam PDF.",
        ))
    return issues


# ---------------------------------------------------------------------------
# RULE 6 [BARU]: Signature Block -- posisi kiri & kanan
# ---------------------------------------------------------------------------
def check_signature_block(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    sig = parsed.signature_block
    if sig is None or not sig.entries:
        issues.append(ValidationIssue(
            section="Signature Block",
            severity="error",
            message="Signature Block tidak ditemukan / tidak bisa dibaca sama sekali.",
        ))
        return issues

    by_position = {e.position: e for e in sig.entries}
    if len(sig.entries) != 3 or not all(p in by_position for p in ("left", "middle", "right")):
        issues.append(ValidationIssue(
            section="Signature Block",
            severity="warning",
            message=(
                f"Jumlah/posisi penandatangan tidak sesuai ekspektasi (kiri/tengah/kanan). "
                f"Ditemukan {len(sig.entries)} penandatangan: "
                + ", ".join(f"{e.position}='{e.name}'" for e in sig.entries)
                + ". Validasi posisi kiri/kanan dilewati."
            ),
        ))
        return issues

    left, middle, right = by_position["left"], by_position["middle"], by_position["right"]
    attendance_entries: List[AttendanceEntry] = (
        parsed.attendance_list.entries if parsed.attendance_list else []
    )

    # --- Cek posisi KANAN: harus External Representative ---
    if EXTERNAL_REP_KEYWORD not in right.role.lower():
        issues.append(ValidationIssue(
            section="Signature Block",
            severity="error",
            message=(
                f"Penandatangan posisi KANAN seharusnya External Representative, "
                f"tapi role yang terbaca: '{right.role}' (nama: '{right.name}')."
            ),
        ))
    else:
        external_attendees = [
            a for a in attendance_entries if EXTERNAL_REP_KEYWORD in a.title_functional.lower()
        ]
        if not external_attendees:
            issues.append(ValidationIssue(
                section="Signature Block",
                severity="warning",
                message="Tidak ada External Representative di Attendance List untuk dicocokkan dengan penandatangan kanan.",
            ))
        elif not any(_names_match(right.name, a.name) for a in external_attendees):
            issues.append(ValidationIssue(
                section="Signature Block",
                severity="error",
                message=(
                    f"Nama penandatangan KANAN ('{right.name}') tidak cocok dengan nama "
                    f"External Representative manapun di Attendance List "
                    f"({', '.join(a.name for a in external_attendees)})."
                ),
            ))

    # --- Cek posisi KIRI: harus anggota AIESEC dengan role tertinggi ---
    eligible = []
    for a in attendance_entries:
        if EXTERNAL_REP_KEYWORD in a.title_functional.lower():
            continue
        rank = _role_rank(a.title_functional)
        if rank is not None:
            eligible.append((rank, a))

    if not eligible:
        issues.append(ValidationIssue(
            section="Signature Block",
            severity="warning",
            message=(
                "Tidak ada anggota AIESEC (selain External Representative) dengan role yang "
                "dikenali di Attendance List, tidak bisa mencocokkan penandatangan kiri."
            ),
        ))
    else:
        eligible.sort(key=lambda t: t[0])  # rank terkecil = paling senior
        highest_rank, highest_attendee = eligible[0]
        if not _names_match(left.name, highest_attendee.name):
            # Cek juga apakah nama kiri bahkan ada di Attendance List sama sekali
            in_attendance = any(_names_match(left.name, a.name) for a in attendance_entries)
            if not in_attendance:
                issues.append(ValidationIssue(
                    section="Signature Block",
                    severity="error",
                    message=(
                        f"Nama penandatangan KIRI ('{left.name}') TIDAK DITEMUKAN sama sekali "
                        f"di Attendance List. Seharusnya penandatangan kiri adalah anggota AIESEC "
                        f"dengan role tertinggi yang hadir, yaitu '{highest_attendee.name}' "
                        f"({highest_attendee.title_functional})."
                    ),
                ))
            else:
                issues.append(ValidationIssue(
                    section="Signature Block",
                    severity="error",
                    message=(
                        f"Penandatangan KIRI ('{left.name}') bukan anggota AIESEC dengan role "
                        f"tertinggi di Attendance List. Seharusnya '{highest_attendee.name}' "
                        f"({highest_attendee.title_functional})."
                    ),
                ))
    return issues


# ---------------------------------------------------------------------------
# RULE 7 [BARU]: Lokasi di Signature Block harus cocok Meeting Location
# ---------------------------------------------------------------------------
def check_signature_location_consistency(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    sig = parsed.signature_block
    if sig is None or not sig.stated_location:
        issues.append(ValidationIssue(
            section="Signature Block",
            severity="warning",
            message="Kalimat pernyataan Signature Block tidak ditemukan/tidak bisa dibaca, tidak bisa mengecek konsistensi lokasi.",
        ))
        return issues

    loc = parsed.meeting_location
    if loc is None:
        return issues  # sudah ditangani oleh check_required_sections

    candidates = []
    if _is_filled(loc.conference_room):
        candidates.append(loc.conference_room.strip())
    if _is_filled(loc.conference_line):
        candidates.append(loc.conference_line.strip())

    if not candidates:
        issues.append(ValidationIssue(
            section="Meeting Location",
            severity="warning",
            message="Conference Room dan Conference Line kosong dua-duanya, tidak bisa mengecek konsistensi lokasi dengan Signature Block.",
        ))
        return issues

    stated = sig.stated_location.strip().lower()
    match = any(stated in c.lower() or c.lower() in stated for c in candidates)
    if not match:
        issues.append(ValidationIssue(
            section="Signature Block",
            severity="error",
            message=(
                f"Lokasi pada kalimat pernyataan tanda tangan ('{sig.stated_location}') "
                f"tidak cocok dengan Meeting Location ({', '.join(candidates)})."
            ),
        ))
    return issues


# ---------------------------------------------------------------------------
# RULE 8 [BARU]: Meeting Location harus terisi konsisten
# ---------------------------------------------------------------------------
def check_meeting_location_filled(parsed: ParsedMoM) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    loc = parsed.meeting_location
    if loc is None:
        return issues

    b = _is_filled(loc.building)
    r = _is_filled(loc.conference_room)
    l = _is_filled(loc.conference_line)
    w = _is_filled(loc.web_address)

    offline_ok = b and r and not l and not w
    online_ok = (not b) and (not r) and l and w

    if not (offline_ok or online_ok):
        issues.append(ValidationIssue(
            section="Meeting Location",
            severity="error",
            message=(
                "Meeting Location harus diisi KONSISTEN: HANYA 'Building' + 'Conference Room' "
                "(untuk rapat offline) ATAU HANYA 'Conference Line' + 'Web Address' (untuk rapat "
                "online) -- tidak boleh campur keduanya, dan tidak boleh kosong semua. "
                f"Status saat ini: Building={'isi' if b else 'kosong'}, "
                f"Conference Room={'isi' if r else 'kosong'}, "
                f"Conference Line={'isi' if l else 'kosong'}, "
                f"Web Address={'isi' if w else 'kosong'}."
            ),
        ))
    return issues


# ---------------------------------------------------------------------------
# ENTRYPOINT
# ---------------------------------------------------------------------------
def validate_mom(parsed: ParsedMoM) -> List[ValidationIssue]:
    """Entrypoint utama: jalankan semua rule, gabungkan hasilnya."""
    issues: List[ValidationIssue] = []
    issues.extend(check_required_sections(parsed))
    issues.extend(check_day_date_consistency(parsed))
    issues.extend(check_meeting_process_bullets(parsed))
    issues.extend(check_meeting_result_points(parsed))
    issues.extend(check_photo_documentation(parsed))
    # check_signature_block() SENGAJA TIDAK dipanggil lagi (keputusan user):
    # aturannya terlalu banyak/kompleks (cocokkan posisi kiri/tengah/kanan
    # dengan hierarki role di Attendance List) dan bergantung pada
    # algoritma clustering kolom yang masih eksperimental. Untuk sekarang
    # bagian ini dicek MANUAL oleh reviewer manusia. Fungsi & parsing-nya
    # tetap ada di kode (tidak dihapus) kalau suatu saat mau diaktifkan lagi.
    issues.extend(check_signature_location_consistency(parsed))
    issues.extend(check_meeting_location_filled(parsed))
    return issues

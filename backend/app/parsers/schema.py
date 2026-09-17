"""
schema.py
Struktur data standar hasil parsing dokumen Meeting Minutes (MoM).
Semua parser (PDF sekarang, mungkin format lain nanti) HARUS mengembalikan
objek ParsedMoM ini. Tujuannya: kode downstream (Rule-Based Validator di
Step 3, RAG di Step 4, LLM Review di Step 5) tidak perlu tahu dokumen
aslinya PDF atau bukan -- mereka cukup baca ParsedMoM.

PERUBAHAN: Signature Block SEKARANG DIPARSING (sebelumnya sengaja
dilewati). Ditambahkan SignatureEntry & SignatureBlock, plus field
has_photo_documentation untuk deteksi ada/tidaknya foto ter-embed di PDF.
"""
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class DocumentHeader:
    """Bagian paling atas dokumen: judul rapat, label 'MINUTES OF MEETING', Recorded by."""
    meeting_title: str = ""     # nama rapat yang tertulis di header (boleh beda tulisan dg Abstract)
    document_label: str = ""    # harusnya selalu "MINUTES OF MEETING"
    recorded_by: str = ""


@dataclass
class Abstract:
    """Ringkasan singkat: nama rapat, tanggal, organisasi, email penyelenggara."""
    meeting_name: str = ""
    date: str = ""           # DISIMPAN SEBAGAI STRING APA ADANYA.
                              # Parsing ke datetime & validasi hari-tanggal
                              # dilakukan di Step 3, bukan di sini -- supaya
                              # parser tidak gagal total kalau formatnya aneh.
    organization: str = ""
    email: str = ""


@dataclass
class AttendanceEntry:
    name: str = ""
    title_functional: str = ""
    presence: str = ""       # contoh isi: "Present", "Absent", "Online"


@dataclass
class AttendanceList:
    entries: List[AttendanceEntry] = field(default_factory=list)


@dataclass
class MeetingLocation:
    building: str = ""
    conference_room: str = ""
    conference_line: str = ""
    web_address: str = ""


@dataclass
class MeetingCountdown:
    day_date: str = ""       # contoh: "Thursday, 16th April 2026"
    start_time: str = ""
    end_time: str = ""


@dataclass
class SpeakerTurn:
    """Satu giliran bicara di dalam kolom 'Details' pada Meeting Process."""
    speaker: str = ""
    points: List[str] = field(default_factory=list)   # bullet points milik speaker ini


@dataclass
class ProcessEntry:
    """Satu baris di tabel Meeting Process (No, Agenda, Details)."""
    no: str = ""
    agenda: str = ""
    speaker_turns: List[SpeakerTurn] = field(default_factory=list)


@dataclass
class MeetingProcess:
    entries: List[ProcessEntry] = field(default_factory=list)


@dataclass
class MeetingResult:
    intro: str = ""                              # kalimat pembuka sebelum list keputusan
    points: List[str] = field(default_factory=list)   # keputusan bernomor


@dataclass
class SignatureEntry:
    """Satu penandatangan di Signature Block (posisi kiri/tengah/kanan)."""
    position: str = ""   # "left", "middle", atau "right"
    name: str = ""
    role: str = ""


@dataclass
class SignatureBlock:
    """
    Seluruh bagian Signature Block: kalimat pernyataan
    ("We, the signature bearers, proclaim...") + daftar penandatangan.
    """
    location_statement: str = ""  # kalimat lengkap pernyataannya
    stated_location: str = ""     # lokasi yang disebut di kalimat itu (setelah kata "in")
    entries: List[SignatureEntry] = field(default_factory=list)


@dataclass
class ParsedMoM:
    """Objek utama: hasil parsing satu dokumen MoM secara lengkap."""
    header: Optional[DocumentHeader] = None
    abstract: Optional[Abstract] = None
    attendance_list: Optional[AttendanceList] = None
    meeting_location: Optional[MeetingLocation] = None
    meeting_countdown: Optional[MeetingCountdown] = None
    meeting_process: Optional[MeetingProcess] = None
    meeting_result: Optional[MeetingResult] = None
    signature_block: Optional[SignatureBlock] = None
    has_photo_documentation: bool = False
    warnings: List[str] = field(default_factory=list)  # pesan non-fatal, misal "section X kosong"
    source_file: str = ""                               # nama file asal, buat tracing

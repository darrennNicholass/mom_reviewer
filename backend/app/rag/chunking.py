"""
chunking.py

Pecah satu ParsedMoM jadi list "chunk" siap di-embed untuk RAG.

Setiap chunk berbentuk dict:
    {
        "id": str,          -- unik, dipakai ChromaDB sebagai primary key
        "text": str,        -- teks yang akan di-embed
        "metadata": dict,   -- info tambahan (nama file, jenis section, dst)
    }

ALASAN pecah per-agenda (bukan 1 dokumen = 1 chunk besar): supaya nanti
saat ada dokumen baru masuk, sistem bisa cari section MANA dari dokumen
lama yang paling mirip (misal "Opening" mirip "Opening" dokumen lain),
bukan cuma "dokumen A mirip dokumen B" secara kasar.
"""

from typing import List, Dict, Any

from ..parsers.schema import ParsedMoM


def _make_chunk(chunk_id: str, text: str, source_file: str, section_type: str, **extra_metadata) -> Dict[str, Any]:
    metadata = {"source_file": source_file, "section_type": section_type}
    metadata.update(extra_metadata)
    return {"id": chunk_id, "text": text.strip(), "metadata": metadata}


def build_chunks(parsed: ParsedMoM, source_file: str) -> List[Dict[str, Any]]:
    """
    Entrypoint utama: ubah 1 ParsedMoM jadi list chunk siap di-embed.
    Chunk dengan teks kosong (misal section yang memang tidak terisi)
    dilewati -- tidak ada gunanya di-embed teks kosong.
    """
    chunks: List[Dict[str, Any]] = []

    # --- Chunk 1: Header + Abstract ---
    if parsed.header and parsed.abstract:
        text = (
            f"Meeting: {parsed.header.meeting_title}\n"
            f"Organized by: {parsed.abstract.organization}\n"
            f"Date: {parsed.abstract.date}\n"
            f"Recorded by: {parsed.header.recorded_by}"
        )
        chunks.append(_make_chunk(
            chunk_id=f"{source_file}::header_abstract",
            text=text,
            source_file=source_file,
            section_type="header_abstract",
        ))

    # --- Chunk 2: Attendance List ---
    if parsed.attendance_list and parsed.attendance_list.entries:
        lines = [
            f"{e.name} ({e.title_functional}) - {e.presence}"
            for e in parsed.attendance_list.entries
        ]
        text = "Attendees:\n" + "\n".join(lines)
        chunks.append(_make_chunk(
            chunk_id=f"{source_file}::attendance",
            text=text,
            source_file=source_file,
            section_type="attendance_list",
        ))

    # --- Chunk 3: Location + Countdown ---
    if parsed.meeting_location or parsed.meeting_countdown:
        parts = []
        if parsed.meeting_location:
            loc = parsed.meeting_location
            parts.append(
                f"Location: Building={loc.building}, Room={loc.conference_room}, "
                f"Line={loc.conference_line}, Web={loc.web_address}"
            )
        if parsed.meeting_countdown:
            cd = parsed.meeting_countdown
            parts.append(f"Schedule: {cd.day_date}, {cd.start_time} - {cd.end_time}")
        text = "\n".join(parts)
        chunks.append(_make_chunk(
            chunk_id=f"{source_file}::location_countdown",
            text=text,
            source_file=source_file,
            section_type="location_countdown",
        ))

    # --- Chunk 4 (banyak): tiap agenda Meeting Process ---
    if parsed.meeting_process:
        for entry in parsed.meeting_process.entries:
            narrative_parts = [f"Agenda: {entry.agenda}"]
            for turn in entry.speaker_turns:
                narrative_parts.append(f"Speaker: {turn.speaker}")
                for point in turn.points:
                    narrative_parts.append(f"- {point}")
            text = "\n".join(narrative_parts)

            if text.strip():
                chunks.append(_make_chunk(
                    chunk_id=f"{source_file}::process::{entry.no}",
                    text=text,
                    source_file=source_file,
                    section_type="meeting_process",
                    agenda_no=entry.no,
                    agenda_title=entry.agenda,
                ))

    # --- Chunk 5: Meeting Result ---
    if parsed.meeting_result and parsed.meeting_result.points:
        text = parsed.meeting_result.intro + "\n" + "\n".join(
            f"{i+1}. {p}" for i, p in enumerate(parsed.meeting_result.points)
        )
        chunks.append(_make_chunk(
            chunk_id=f"{source_file}::result",
            text=text,
            source_file=source_file,
            section_type="meeting_result",
        ))

    return chunks

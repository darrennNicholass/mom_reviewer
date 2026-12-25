from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class DocumentHeader:
    meeting_title: str = ""
    document_label: str = ""
    recorded_by: str = ""


@dataclass
class Abstract:
    meeting_name: str = ""
    date: str = ""
    organization: str = ""
    email: str = ""


@dataclass
class AttendanceEntry:
    name: str = ""
    title_functional: str = ""
    presence: str = ""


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
    day_date: str = ""
    start_time: str = ""
    end_time: str = ""


@dataclass
class SpeakerTurn:
    speaker: str = ""
    points: List[str] = field(default_factory=list)


@dataclass
class ProcessEntry:
    no: str = ""
    agenda: str = ""
    speaker_turns: List[SpeakerTurn] = field(default_factory=list)


@dataclass
class MeetingProcess:
    entries: List[ProcessEntry] = field(default_factory=list)


@dataclass
class MeetingResult:
    intro: str = ""
    points: List[str] = field(default_factory=list)


@dataclass
class SignatureEntry:
    position: str = ""   # "left", "middle", atau "right"
    name: str = ""
    role: str = ""


@dataclass
class SignatureBlock:
    location_statement: str = ""
    stated_location: str = ""
    entries: List[SignatureEntry] = field(default_factory=list)


@dataclass
class ParsedMoM:
    header: Optional[DocumentHeader] = None
    abstract: Optional[Abstract] = None
    attendance_list: Optional[AttendanceList] = None
    meeting_location: Optional[MeetingLocation] = None
    meeting_countdown: Optional[MeetingCountdown] = None
    meeting_process: Optional[MeetingProcess] = None
    meeting_result: Optional[MeetingResult] = None
    signature_block: Optional[SignatureBlock] = None
    has_photo_documentation: bool = False
    warnings: List[str] = field(default_factory=list)
    source_file: str = ""

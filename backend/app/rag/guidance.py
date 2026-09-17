"""A strict information boundary: source text never enters the review prompt.

Retrieved chunks may contain arbitrary confidential or malicious text. Only
these hardcoded structural descriptions can leave retrieval for generation.
No source-provided substring, filename, attendee, date, or identifier is copied.
"""
import re


def reference_guidance(examples: list[dict]) -> str:
    descriptions = []
    for example in examples:
        section = example.get("metadata", {}).get("section_type")
        text = example.get("text", "")
        if not isinstance(text, str):
            continue
        if section == "meeting_process":
            parts = ["Meeting Process: an agenda is presented as a separate item."]
            if re.search(r"^Speaker\s*:", text, re.MULTILINE | re.IGNORECASE):
                parts.append("Speaker labels identify contributions.")
            if re.search(r"^\s*[-•●]\s+", text, re.MULTILINE):
                parts.append("Contributions use bullet points.")
            description = " ".join(parts)
        elif section == "meeting_result":
            description = "Meeting Result: decisions are presented in a dedicated section."
            if re.search(r"^\s*\d+\.\s+", text, re.MULTILINE):
                description += " Decisions use a numbered list."
        elif section == "header_abstract":
            description = "Header and Abstract: meeting identity, organizer, date, and recorder have labeled fields."
        elif section == "attendance_list":
            description = "Attendance List: participant entries include name, functional role, and presence."
        elif section == "location_countdown":
            description = "Location and Countdown: location, meeting date, and start/end times have labeled fields."
        else:
            continue
        if description not in descriptions:
            descriptions.append(description)
    return "\n".join(descriptions) or "No structural reference guidance is available."

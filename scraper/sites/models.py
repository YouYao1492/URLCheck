from dataclasses import dataclass


@dataclass
class Seminar:
    """Represents a seminar/event entry."""
    title: str
    date: str          # Format: YYYY-MM-DD
    location: str
    link: str          # Registration link or event detail page
    source: str = ""   # Source website name
"""The expected CSV schema: canonical fields and the column headers accepted for each.

Evidence: the user's LinkedIn export has `First Name, Last Name, URL, Email Address, Company, Position,
Connected On` after three note lines. Aliases cover common variations. Which fields are required is
configured with CSV_REQUIRED_COLUMNS.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    aliases: tuple[str, ...]


FIELDS: tuple[Field, ...] = (
    Field("first_name", "First Name", ("First Name", "FirstName", "Given Name")),
    Field("last_name", "Last Name", ("Last Name", "LastName", "Surname", "Family Name")),
    Field("profile_url", "URL", ("URL", "Profile URL", "LinkedIn URL", "LinkedIn Profile", "Profile")),
    Field("email", "Email Address", ("Email Address", "Email", "E-mail", "E-mail Address")),
    Field("company", "Company", ("Company", "Organization", "Organisation", "Employer", "Company Name")),
    Field("position", "Position", ("Position", "Job Title", "Title", "Designation")),
    Field("connected_on", "Connected On", ("Connected On", "Connected Date", "Connection Date", "Connected")),
)
FIELD_KEYS = tuple(f.key for f in FIELDS)
LABELS = {f.key: f.label for f in FIELDS}


def normalize_header(value: str) -> str:
    """'  Email-Address ' -> 'emailaddress'. Case, spaces and punctuation don't matter."""
    return re.sub(r"[^a-z0-9]", "", value.lower())


_ALIAS_TO_FIELD = {normalize_header(alias): f.key for f in FIELDS for alias in f.aliases}


def field_for_header(header: str) -> str | None:
    return _ALIAS_TO_FIELD.get(normalize_header(header))

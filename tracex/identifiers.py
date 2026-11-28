"""Local-only identifier parsing. No DNS or contact discovery."""
from dataclasses import dataclass
import re
import unicodedata

import phonenumbers
from email_validator import EmailNotValidError, validate_email


@dataclass(frozen=True)
class Identifier:
    kind: str
    value: str
    masked: str
    details: dict

    def view(self):
        return {"kind": self.kind, "masked": self.masked, "details": self.details}


def identify(raw: str, region: str | None = None, kind: str | None = None) -> Identifier:
    value = raw.strip()
    if not value or len(value) > 320 or any(ord(c) < 32 for c in raw):
        raise ValueError("Enter one identifier, up to 320 printable characters.")
    if kind in (None, "auto"):
        if re.fullmatch(r"@?[\w.-]+@[A-Za-z0-9.-]+", value) and value.startswith("@"):
            kind = "username"  # Explicit federated @user@host notation
        elif "@" in value.lstrip("@"):
            kind = "email"
        elif value.startswith("+") or re.fullmatch(r"[\d\s().-]+", value):
            kind = "phone"
        elif any(c.isspace() for c in value):
            kind = "name"
        else:
            kind = "username"
    if kind == "name":
        name = " ".join(unicodedata.normalize("NFC", value).split())
        if (not 2 <= len(name) <= 100 or not any(c.isalpha() for c in name)
                or not all(c.isalnum() or unicodedata.category(c).startswith("M")
                           or c in " .&'’()-–" for c in name)):
            raise ValueError("Enter a public organization or professional display name, up to 100 characters.")
        return Identifier("name", name, name, {})
    if kind == "email":
        try:
            email = validate_email(value, check_deliverability=False)
        except EmailNotValidError:
            raise ValueError("Enter a valid email address.") from None
        return Identifier(kind, email.normalized, "***@" + email.domain,
                          {"domain": email.domain, "ascii_domain": email.ascii_domain,
                           "validation": "Syntax validated locally; mailbox control unknown."})
    if kind == "phone":
        if not re.fullmatch(r"\+?[\d\s().-]+", value):
            raise ValueError("Enter a phone number without letters or extensions.")
        region = region.upper() if region else None
        if not value.startswith("+") and region not in phonenumbers.SUPPORTED_REGIONS:
            raise ValueError("Supply a two-letter region for a national phone number.")
        try:
            number = phonenumbers.parse(value, region)
        except phonenumbers.NumberParseException:
            raise ValueError("Invalid international or national number.") from None
        if not phonenumbers.is_valid_number(number):
            raise ValueError("Number does not match the numbering plan.")
        normalized = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
        from phonenumbers import carrier, timezone
        zones = [z for z in timezone.time_zones_for_number(number) if z != "Etc/Unknown"]
        return Identifier(kind, normalized, f"+{number.country_code} … {normalized[-2:]}",
                          {"country_calling_code": number.country_code,
                           "region": phonenumbers.region_code_for_number(number),
                           "number_type": phonenumbers.PhoneNumberType.to_string(phonenumbers.number_type(number)),
                           "original_carrier_allocation": carrier.name_for_number(number, "en") or None,
                           "numbering_plan_time_zones": list(zones),
                           "validation": "Valid numbering pattern; subscriber unknown."})
    if kind != "username":
        raise ValueError("Unknown identifier type.")
    handle = value.removeprefix("@")
    if handle == "-1" and value == "-1":
        return Identifier(kind, handle, handle, {})  # Stack Exchange Community system account
    if len(handle) > 253 or not re.fullmatch(r"[\w][\w.@-]*", handle) or handle.count("@") > 1:
        raise ValueError("Enter a username or qualified handle, without a profile URL.")
    if "@" in handle:
        host = handle.split("@")[1]
        if not all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                   for label in host.split(".")):
            raise ValueError("Enter a qualified handle with a valid server name.")
    return Identifier(kind, handle, handle, {})

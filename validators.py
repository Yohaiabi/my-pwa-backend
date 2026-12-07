"""Server-side input validation.

Every public function takes a raw value from the request body and returns a
cleaned value, or raises ValidationError with a message safe to show to the
client. app.py turns ValidationError into a JSON 400.

Rules mirror the React client (Auth.jsx) so the two never disagree, but the
server is the one that is enforced: anyone can call the API without the UI.
"""
import re

EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-]{2,}$")
EMAIL_MAX_LEN = 254
PASSWORD_MIN_LEN = 8
PASSWORD_MAX_LEN = 72          # bcrypt silently ignores bytes past 72
NAME_MAX_LEN = 100             # columns are VARCHAR(255); 100 keeps the UI sane
NOTES_MAX_LEN = 2000
URL_MAX_LEN = 500              # video_url VARCHAR(500)
SETS_MAX = 100
REPS_MAX = 1000
WEIGHT_MAX = 999.99            # in the exercise's own unit; NUMERIC(5,2)
WEIGHT_UNITS = ("kg", "lb")


class ValidationError(ValueError):
    """Raised for client input that must be rejected with a 400."""


def validate_email(value):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("Email is required.")
    email = value.strip().lower()
    if len(email) > EMAIL_MAX_LEN or not EMAIL_RE.match(email):
        raise ValidationError("Invalid email format.")
    return email


def validate_password(value):
    if not isinstance(value, str) or not value:
        raise ValidationError("Password is required.")
    if len(value) < PASSWORD_MIN_LEN:
        raise ValidationError(f"Password must be at least {PASSWORD_MIN_LEN} characters long.")
    if len(value.encode("utf-8")) > PASSWORD_MAX_LEN:
        raise ValidationError(f"Password must be at most {PASSWORD_MAX_LEN} characters long.")
    if not re.search(r"\d", value) or not re.search(r"[a-zA-Z]", value):
        raise ValidationError("Password must contain both letters and numbers.")
    return value


def validate_name(value, field="Name", max_len=NAME_MAX_LEN):
    """Non-empty, trimmed, single-line text such as a plan or exercise name."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} is required.")
    name = " ".join(value.split())  # trim + collapse inner whitespace
    if len(name) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters long.")
    return name


def validate_int(value, field, min_value=0, max_value=None):
    """Integer in range. None, "" and missing mean 0 (matches the client,
    which sends 0 for an empty input). Bools and floats are rejected."""
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a whole number.")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value.strip())
    if not isinstance(value, int):
        raise ValidationError(f"{field} must be a whole number.")
    if value < min_value or (max_value is not None and value > max_value):
        raise ValidationError(f"{field} must be between {min_value} and {max_value}.")
    return value


def validate_number(value, field, min_value=0.0, max_value=None):
    """Non-negative decimal such as a weight. None/"" mean 0."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a number.")
    if number != number or number in (float("inf"), float("-inf")):
        raise ValidationError(f"{field} must be a number.")
    if number < min_value or (max_value is not None and number > max_value):
        raise ValidationError(f"{field} must be between {min_value:g} and {max_value:g}.")
    return number


def validate_weight_unit(value, field="Weight unit"):
    """"kg" or "lb". None/"" mean "not given" and return None."""
    if value is None or value == "":
        return None
    if value not in WEIGHT_UNITS:
        raise ValidationError(f"{field} must be one of: {', '.join(WEIGHT_UNITS)}")
    return value


def validate_url(value, field="Video URL"):
    """Optional http(s) URL. Blocks javascript: and other schemes that the
    client would otherwise render straight into an <a href>."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    url = value.strip()
    if not url:
        return ""
    if len(url) > URL_MAX_LEN:
        raise ValidationError(f"{field} is too long.")
    if not re.match(r"^https?://[^\s]+$", url, re.IGNORECASE):
        raise ValidationError(f"{field} must start with http:// or https://.")
    return url


def validate_text(value, field="Notes", max_len=NOTES_MAX_LEN):
    """Optional free text; None becomes ""."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    if len(value) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters long.")
    return value.strip()


def validate_id_list(value, field="exercise_ids", max_items=500):
    """Non-empty list of distinct positive integer IDs."""
    if not isinstance(value, list) or not value:
        raise ValidationError(f"{field} must be a non-empty list.")
    if len(value) > max_items:
        raise ValidationError(f"{field} has too many items.")
    ids = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
            raise ValidationError(f"{field} must contain positive whole numbers only.")
        ids.append(item)
    if len(set(ids)) != len(ids):
        raise ValidationError(f"{field} must not contain duplicates.")
    return ids

# utils/validators.py
"""
Input Validators - Comprehensive validation functions for all inputs
"""

import re
from typing import Any, Optional, Tuple, List, Dict
from datetime import datetime


def validate_email(email: str) -> Tuple[bool, Optional[str]]:
    """
    Validate email format

    Args:
        email: Email address string

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not email or not isinstance(email, str):
        return False, "Email is required"

    email = email.strip()

    # Basic email regex pattern
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'

    if not re.match(pattern, email):
        return False, "Invalid email format"

    if len(email) > 254:
        return False, "Email is too long"

    return True, None


def validate_password(password: str, min_length: int = 6, require_special: bool = False) -> Tuple[bool, Optional[str]]:
    """
    Validate password strength

    Args:
        password: Password string
        min_length: Minimum password length
        require_special: Require special characters

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not password or not isinstance(password, str):
        return False, "Password is required"

    if len(password) < min_length:
        return False, f"Password must be at least {min_length} characters long"

    if len(password) > 128:
        return False, "Password is too long (max 128 characters)"

    # Check for at least one letter
    if not re.search(r'[a-zA-Z]', password):
        return False, "Password must contain at least one letter"

    # Check for at least one digit
    if not re.search(r'\d', password):
        return False, "Password must contain at least one digit"

    # Check for special characters if required
    if require_special and not re.search(r'[!@#$%^&*()_+\-=\[\]{};:\'",.<>?/\\|`~]', password):
        return False, "Password must contain at least one special character"

    return True, None


def validate_user_id(user_id: str, allowed_prefixes: Optional[List[str]] = None) -> Tuple[bool, Optional[str]]:
    """
    Validate user ID format

    Args:
        user_id: User ID string
        allowed_prefixes: List of allowed prefixes (e.g., ['STU', 'TCH', 'ADM'])

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not user_id or not isinstance(user_id, str):
        return False, "User ID is required"

    user_id = user_id.strip()

    if len(user_id) < 3:
        return False, "User ID is too short"

    if len(user_id) > 20:
        return False, "User ID is too long"

    # Check alphanumeric with hyphens/underscores
    if not re.match(r'^[A-Z0-9_-]+$', user_id):
        return False, "User ID must contain only uppercase letters, numbers, hyphens, and underscores"

    # Check prefix if specified
    if allowed_prefixes:
        if not any(user_id.startswith(prefix) for prefix in allowed_prefixes):
            return False, f"User ID must start with one of: {', '.join(allowed_prefixes)}"

    return True, None


def validate_name(name: str, min_length: int = 2, max_length: int = 100) -> Tuple[bool, Optional[str]]:
    """
    Validate name (full name, first name, etc.)

    Args:
        name: Name string
        min_length: Minimum length
        max_length: Maximum length

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not name or not isinstance(name, str):
        return False, "Name is required"

    name = name.strip()

    if len(name) < min_length:
        return False, f"Name must be at least {min_length} characters"

    if len(name) > max_length:
        return False, f"Name must not exceed {max_length} characters"

    # Allow letters, spaces, hyphens, apostrophes
    if not re.match(r'^[a-zA-Z\s\'-]+$', name):
        return False, "Name must contain only letters, spaces, hyphens, and apostrophes"

    return True, None


def validate_phone(phone: str) -> Tuple[bool, Optional[str]]:
    """
    Validate phone number

    Args:
        phone: Phone number string

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not phone or not isinstance(phone, str):
        return False, "Phone number is required"

    # Remove common separators
    clean_phone = re.sub(r'[\s\-\(\)\+]', '', phone)

    # Check if all remaining characters are digits
    if not clean_phone.isdigit():
        return False, "Phone number must contain only digits"

    # Check length (typically 10-15 digits)
    if len(clean_phone) < 10 or len(clean_phone) > 15:
        return False, "Phone number must be between 10 and 15 digits"

    return True, None


def validate_date(date_str: str, date_format: str = "%Y-%m-%d") -> Tuple[bool, Optional[str]]:
    """
    Validate date format

    Args:
        date_str: Date string
        date_format: Expected date format

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not date_str or not isinstance(date_str, str):
        return False, "Date is required"

    try:
        datetime.strptime(date_str, date_format)
        return True, None
    except ValueError:
        return False, f"Invalid date format. Expected {date_format}"


def validate_date_range(start_date: str, end_date: str, date_format: str = "%Y-%m-%d") -> Tuple[bool, Optional[str]]:
    """
    Validate date range (start before end)

    Args:
        start_date: Start date string
        end_date: End date string
        date_format: Date format

    Returns:
        Tuple of (is_valid, error_message)
    """
    # Validate individual dates
    is_valid, error = validate_date(start_date, date_format)
    if not is_valid:
        return False, f"Start date: {error}"

    is_valid, error = validate_date(end_date, date_format)
    if not is_valid:
        return False, f"End date: {error}"

    # Compare dates
    start = datetime.strptime(start_date, date_format)
    end = datetime.strptime(end_date, date_format)

    if start > end:
        return False, "Start date must be before end date"

    return True, None


def validate_number_range(value: Any, min_value: Optional[float] = None,
                         max_value: Optional[float] = None) -> Tuple[bool, Optional[str]]:
    """
    Validate number is within range

    Args:
        value: Numeric value
        min_value: Minimum allowed value
        max_value: Maximum allowed value

    Returns:
        Tuple of (is_valid, error_message)
    """
    try:
        num = float(value)
    except (ValueError, TypeError):
        return False, "Value must be a number"

    if min_value is not None and num < min_value:
        return False, f"Value must be at least {min_value}"

    if max_value is not None and num > max_value:
        return False, f"Value must not exceed {max_value}"

    return True, None


def validate_string_length(value: str, min_length: Optional[int] = None,
                          max_length: Optional[int] = None) -> Tuple[bool, Optional[str]]:
    """
    Validate string length

    Args:
        value: String value
        min_length: Minimum length
        max_length: Maximum length

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(value, str):
        return False, "Value must be a string"

    length = len(value.strip())

    if min_length is not None and length < min_length:
        return False, f"Value must be at least {min_length} characters"

    if max_length is not None and length > max_length:
        return False, f"Value must not exceed {max_length} characters"

    return True, None


def validate_choice(value: Any, allowed_values: List[Any]) -> Tuple[bool, Optional[str]]:
    """
    Validate value is in allowed list

    Args:
        value: Value to check
        allowed_values: List of allowed values

    Returns:
        Tuple of (is_valid, error_message)
    """
    if value not in allowed_values:
        return False, f"Value must be one of: {', '.join(map(str, allowed_values))}"

    return True, None


def validate_url(url: str) -> Tuple[bool, Optional[str]]:
    """
    Validate URL format

    Args:
        url: URL string

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not url or not isinstance(url, str):
        return False, "URL is required"

    # Basic URL pattern
    pattern = r'^https?://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(/.*)?$'

    if not re.match(pattern, url):
        return False, "Invalid URL format"

    if len(url) > 2048:
        return False, "URL is too long"

    return True, None


def validate_alphanumeric(value: str, allow_spaces: bool = False) -> Tuple[bool, Optional[str]]:
    """
    Validate alphanumeric value

    Args:
        value: String value
        allow_spaces: Allow spaces in value

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not value or not isinstance(value, str):
        return False, "Value is required"

    if allow_spaces:
        pattern = r'^[a-zA-Z0-9\s]+$'
        error_msg = "Value must contain only letters, numbers, and spaces"
    else:
        pattern = r'^[a-zA-Z0-9]+$'
        error_msg = "Value must contain only letters and numbers"

    if not re.match(pattern, value):
        return False, error_msg

    return True, None


def sanitize_input(value: str, max_length: int = 1000) -> str:
    """
    Sanitize user input (remove dangerous characters)

    Args:
        value: Input string
        max_length: Maximum allowed length

    Returns:
        Sanitized string
    """
    if not isinstance(value, str):
        return ""

    # Remove null bytes
    value = value.replace('\x00', '')

    # Strip leading/trailing whitespace
    value = value.strip()

    # Truncate to max length
    if len(value) > max_length:
        value = value[:max_length]

    return value


def validate_json_structure(data: Dict, required_fields: List[str]) -> Tuple[bool, Optional[str]]:
    """
    Validate JSON structure has required fields

    Args:
        data: Dictionary to validate
        required_fields: List of required field names

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(data, dict):
        return False, "Data must be a valid JSON object"

    missing_fields = [field for field in required_fields if field not in data]

    if missing_fields:
        return False, f"Missing required fields: {', '.join(missing_fields)}"

    return True, None


def validate_list_items(items: List, item_validator: callable) -> Tuple[List[Any], List[Dict]]:
    """
    Validate list of items using a validator function

    Args:
        items: List of items to validate
        item_validator: Function that validates a single item

    Returns:
        Tuple of (valid_items, invalid_items_with_errors)
    """
    valid = []
    invalid = []

    for idx, item in enumerate(items):
        is_valid, error = item_validator(item)
        if is_valid:
            valid.append(item)
        else:
            invalid.append({
                "index": idx,
                "item": item,
                "error": error
            })

    return valid, invalid


def validate_course_code(code: str) -> Tuple[bool, Optional[str]]:
    """
    Validate course code format

    Args:
        code: Course code string

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not code or not isinstance(code, str):
        return False, "Course code is required"

    code = code.strip().upper()

    # Typical format: CSE101, MATH-201, etc.
    if not re.match(r'^[A-Z]{2,5}[-]?[0-9]{2,4}$', code):
        return False, "Invalid course code format (e.g., CSE101, MATH-201)"

    return True, None


def validate_grade(grade: str) -> Tuple[bool, Optional[str]]:
    """
    Validate grade value

    Args:
        grade: Grade string

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not grade or not isinstance(grade, str):
        return False, "Grade is required"

    valid_grades = ['A+', 'A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'C-', 'D+', 'D', 'F', 'I', 'W']

    if grade.upper() not in valid_grades:
        return False, f"Invalid grade. Must be one of: {', '.join(valid_grades)}"

    return True, None


def validate_percentage(value: Any) -> Tuple[bool, Optional[str]]:
    """
    Validate percentage value (0-100)

    Args:
        value: Percentage value

    Returns:
        Tuple of (is_valid, error_message)
    """
    return validate_number_range(value, 0, 100)


def validate_gpa(value: Any) -> Tuple[bool, Optional[str]]:
    """
    Validate GPA value (0.0-4.0)

    Args:
        value: GPA value

    Returns:
        Tuple of (is_valid, error_message)
    """
    return validate_number_range(value, 0.0, 4.0)


def validate_no_sql_injection(value: str) -> Tuple[bool, Optional[str]]:
    """
    Basic NoSQL injection detection

    Args:
        value: Input string

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(value, str):
        return True, None

    # Check for common NoSQL injection patterns
    dangerous_patterns = [
        r'\$where',
        r'\$ne',
        r'\$gt',
        r'\$lt',
        r'\$regex',
        r'javascript:',
        r'<script',
    ]

    for pattern in dangerous_patterns:
        if re.search(pattern, value, re.IGNORECASE):
            return False, "Invalid input detected"

    return True, None


def validate_and_sanitize(value: str, validator: callable) -> Tuple[bool, Optional[str], str]:
    """
    Validate and sanitize input in one step

    Args:
        value: Input string
        validator: Validation function

    Returns:
        Tuple of (is_valid, error_message, sanitized_value)
    """
    sanitized = sanitize_input(value)
    is_valid, error = validator(sanitized)

    return is_valid, error, sanitized

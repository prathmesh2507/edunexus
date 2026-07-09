# utils/helper.py
"""
Helper Functions - Common utility functions used across the application
"""

from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import random
import string


def generate_random_id(prefix: str = "", length: int = 6) -> str:
    """
    Generate random alphanumeric ID

    Args:
        prefix: Prefix for the ID
        length: Length of random part

    Returns:
        Random ID string
    """
    random_part = "".join(random.choices(string.ascii_uppercase + string.digits, k=length))
    return f"{prefix}{random_part}" if prefix else random_part


def format_datetime(dt: datetime, format_str: str = "%Y-%m-%d %H:%M:%S") -> str:
    """
    Format datetime object to string

    Args:
        dt: Datetime object
        format_str: Format string

    Returns:
        Formatted datetime string
    """
    if not dt:
        return ""
    return dt.strftime(format_str)


def parse_datetime(dt_str: str, format_str: str = "%Y-%m-%d") -> Optional[datetime]:
    """
    Parse datetime string to datetime object

    Args:
        dt_str: Datetime string
        format_str: Format string

    Returns:
        Datetime object or None
    """
    try:
        return datetime.strptime(dt_str, format_str)
    except (ValueError, TypeError):
        return None


def get_current_timestamp() -> datetime:
    """Get current UTC timestamp"""
    return datetime.utcnow()


def get_current_date_str() -> str:
    """Get current date in YYYY-MM-DD format"""
    return datetime.utcnow().strftime("%Y-%m-%d")


def calculate_age(birth_date: str) -> Optional[int]:
    """
    Calculate age from birth date

    Args:
        birth_date: Birth date in YYYY-MM-DD format

    Returns:
        Age in years or None
    """
    try:
        birth_dt = datetime.strptime(birth_date, "%Y-%m-%d")
        today = datetime.utcnow()
        age = today.year - birth_dt.year - ((today.month, today.day) < (birth_dt.month, birth_dt.day))
        return age
    except (ValueError, TypeError):
        return None


def paginate_results(items: List, page: int = 1, per_page: int = 20) -> Dict[str, Any]:
    """
    Paginate list of items

    Args:
        items: List of items
        page: Page number (1-indexed)
        per_page: Items per page

    Returns:
        Paginated result with metadata
    """
    total_items = len(items)
    total_pages = (total_items + per_page - 1) // per_page

    # Ensure page is valid
    page = max(1, min(page, total_pages if total_pages > 0 else 1))

    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page

    return {
        "items": items[start_idx:end_idx],
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total_items": total_items,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1
        }
    }


def build_response(status: str, data: Any = None, message: str = "",
                   errors: Optional[List] = None) -> Dict[str, Any]:
    """
    Build standardized API response

    Args:
        status: Response status ("ok", "error")
        data: Response data
        message: Response message
        errors: List of errors

    Returns:
        Response dictionary
    """
    response = {"status": status}

    if message:
        response["message"] = message

    if data is not None:
        response["data"] = data

    if errors:
        response["errors"] = errors

    return response


def success_response(data: Any = None, message: str = "Success") -> Dict[str, Any]:
    """Build success response"""
    return build_response("ok", data=data, message=message)


def error_response(message: str, errors: Optional[List] = None) -> Dict[str, Any]:
    """Build error response"""
    return build_response("error", message=message, errors=errors)


def mask_sensitive_data(data: Dict[str, Any], fields_to_mask: List[str]) -> Dict[str, Any]:
    """
    Mask sensitive fields in dictionary

    Args:
        data: Dictionary with data
        fields_to_mask: List of field names to mask

    Returns:
        Dictionary with masked fields
    """
    masked = data.copy()
    for field in fields_to_mask:
        if field in masked:
            masked[field] = "***MASKED***"
    return masked


def remove_fields(data: Dict[str, Any], fields_to_remove: List[str]) -> Dict[str, Any]:
    """
    Remove specific fields from dictionary

    Args:
        data: Dictionary with data
        fields_to_remove: List of field names to remove

    Returns:
        Dictionary with fields removed
    """
    return {k: v for k, v in data.items() if k not in fields_to_remove}


def filter_none_values(data: Dict[str, Any]) -> Dict[str, Any]:
    """Remove keys with None values from dictionary"""
    return {k: v for k, v in data.items() if v is not None}


def convert_objectid_to_str(data: Any) -> Any:
    """
    Convert MongoDB ObjectId to string recursively

    Args:
        data: Data to convert (dict, list, or single value)

    Returns:
        Data with ObjectIds converted to strings
    """
    from bson import ObjectId

    if isinstance(data, dict):
        return {k: convert_objectid_to_str(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [convert_objectid_to_str(item) for item in data]
    elif isinstance(data, ObjectId):
        return str(data)
    else:
        return data


def safe_int_convert(value: Any, default: int = 0) -> int:
    """
    Safely convert value to integer

    Args:
        value: Value to convert
        default: Default value if conversion fails

    Returns:
        Integer value or default
    """
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def safe_float_convert(value: Any, default: float = 0.0) -> float:
    """
    Safely convert value to float

    Args:
        value: Value to convert
        default: Default value if conversion fails

    Returns:
        Float value or default
    """
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def truncate_string(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """
    Truncate string to max length

    Args:
        text: Text to truncate
        max_length: Maximum length
        suffix: Suffix to add if truncated

    Returns:
        Truncated string
    """
    if not text or len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def get_academic_year() -> str:
    """
    Get current academic year string

    Returns:
        Academic year (e.g., "2026-2027")
    """
    now = datetime.utcnow()
    # Academic year typically starts in August/September
    if now.month >= 8:
        return f"{now.year}-{now.year + 1}"
    else:
        return f"{now.year - 1}-{now.year}"


def get_semester_from_date(date: Optional[datetime] = None) -> int:
    """
    Determine semester from date

    Args:
        date: Date to check (defaults to current date)

    Returns:
        Semester number (1 or 2)
    """
    if date is None:
        date = datetime.utcnow()

    # Semester 1: August to December
    # Semester 2: January to May
    if date.month >= 8 or date.month <= 12:
        return 1
    else:
        return 2


def calculate_percentage(obtained: float, total: float, decimal_places: int = 2) -> float:
    """
    Calculate percentage

    Args:
        obtained: Obtained value
        total: Total value
        decimal_places: Number of decimal places

    Returns:
        Percentage value
    """
    if total == 0:
        return 0.0
    return round((obtained / total) * 100, decimal_places)


def get_month_name(month_number: int) -> str:
    """
    Get month name from number

    Args:
        month_number: Month number (1-12)

    Returns:
        Month name
    """
    months = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
    ]
    if 1 <= month_number <= 12:
        return months[month_number - 1]
    return "Invalid"


def generate_otp(length: int = 6) -> str:
    """
    Generate numeric OTP

    Args:
        length: OTP length

    Returns:
        OTP string
    """
    return "".join(random.choices(string.digits, k=length))


def is_weekend(date: Optional[datetime] = None) -> bool:
    """
    Check if date is weekend

    Args:
        date: Date to check (defaults to current date)

    Returns:
        True if weekend
    """
    if date is None:
        date = datetime.utcnow()
    return date.weekday() >= 5  # 5=Saturday, 6=Sunday


def get_weekday_name(date: Optional[datetime] = None) -> str:
    """
    Get weekday name

    Args:
        date: Date to check (defaults to current date)

    Returns:
        Weekday name
    """
    if date is None:
        date = datetime.utcnow()
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    return days[date.weekday()]


def merge_dicts(*dicts: Dict) -> Dict:
    """
    Merge multiple dictionaries

    Args:
        *dicts: Dictionaries to merge

    Returns:
        Merged dictionary
    """
    result = {}
    for d in dicts:
        if d:
            result.update(d)
    return result


def group_by(items: List[Dict], key: str) -> Dict[Any, List[Dict]]:
    """
    Group list of dictionaries by key

    Args:
        items: List of dictionaries
        key: Key to group by

    Returns:
        Dictionary with grouped items
    """
    grouped = {}
    for item in items:
        group_key = item.get(key)
        if group_key not in grouped:
            grouped[group_key] = []
        grouped[group_key].append(item)
    return grouped


def unique_list(items: List) -> List:
    """
    Get unique items from list while preserving order

    Args:
        items: List with potential duplicates

    Returns:
        List with unique items
    """
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def chunks(items: List, chunk_size: int) -> List[List]:
    """
    Split list into chunks

    Args:
        items: List to split
        chunk_size: Size of each chunk

    Returns:
        List of chunks
    """
    return [items[i:i + chunk_size] for i in range(0, len(items), chunk_size)]


def flatten_list(nested_list: List[List]) -> List:
    """
    Flatten nested list

    Args:
        nested_list: Nested list

    Returns:
        Flattened list
    """
    return [item for sublist in nested_list for item in sublist]


def dict_to_query_string(params: Dict[str, Any]) -> str:
    """
    Convert dictionary to URL query string

    Args:
        params: Dictionary of parameters

    Returns:
        Query string
    """
    from urllib.parse import urlencode
    return urlencode(params)


def is_valid_mongo_id(id_str: str) -> bool:
    """
    Check if string is valid MongoDB ObjectId

    Args:
        id_str: ID string

    Returns:
        True if valid ObjectId format
    """
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        ObjectId(id_str)
        return True
    except (InvalidId, TypeError):
        return False

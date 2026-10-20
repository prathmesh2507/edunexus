# models/library_model.py
"""
Library Model - Business logic for library and book management
"""

from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import random
import string


def generate_book_id(prefix: str = "BK") -> str:
    """
    Generate unique book ID

    Args:
        prefix: Prefix for book ID

    Returns:
        Book ID (e.g., "BK123456")
    """
    random_digits = "".join(random.choices(string.digits, k=6))
    return f"{prefix}{random_digits}"


def generate_isbn() -> str:
    """
    Generate mock ISBN-13 for testing

    Returns:
        ISBN-13 format string
    """
    isbn = "978" + "".join(random.choices(string.digits, k=10))
    return isbn


def validate_book_data(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Validate book data

    Args:
        data: Dictionary containing book fields

    Returns:
        Tuple of (is_valid, error_message)
    """
    required_fields = ["title", "author", "category"]

    for field in required_fields:
        if field not in data or not str(data[field]).strip():
            return False, f"Missing or empty required field: {field}"

    # Validate title length
    if len(data["title"]) < 2:
        return False, "Title must be at least 2 characters"

    if len(data["title"]) > 200:
        return False, "Title must not exceed 200 characters"

    # Validate author
    if len(data["author"]) < 2:
        return False, "Author name must be at least 2 characters"

    # Validate copies if provided
    if "total_copies" in data:
        try:
            copies = int(data["total_copies"])
            if copies < 0:
                return False, "Total copies cannot be negative"
        except (ValueError, TypeError):
            return False, "Total copies must be a valid number"

    # Validate ISBN format if provided
    if data.get("isbn"):
        isbn = data["isbn"].replace("-", "").replace(" ", "")
        if not (len(isbn) == 10 or len(isbn) == 13):
            return False, "ISBN must be 10 or 13 digits"
        if not isbn.isdigit():
            return False, "ISBN must contain only digits"

    return True, None


def validate_issue_data(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Validate book issue data

    Args:
        data: Dictionary containing issue fields

    Returns:
        Tuple of (is_valid, error_message)
    """
    required_fields = ["book_id", "student_id", "issue_date"]

    for field in required_fields:
        if field not in data or not data[field]:
            return False, f"Missing required field: {field}"

    # Validate date format
    try:
        datetime.strptime(data["issue_date"], "%Y-%m-%d")
    except ValueError:
        return False, "Issue date must be in YYYY-MM-DD format"

    return True, None


def calculate_due_date(issue_date: str, days: int = 14) -> str:
    """
    Calculate book return due date

    Args:
        issue_date: Issue date in YYYY-MM-DD format
        days: Number of days for return (default 14)

    Returns:
        Due date in YYYY-MM-DD format
    """
    issue_dt = datetime.strptime(issue_date, "%Y-%m-%d")
    due_dt = issue_dt + timedelta(days=days)
    return due_dt.strftime("%Y-%m-%d")


def calculate_fine(due_date: str, return_date: str, fine_per_day: float = 2.0) -> float:
    """
    Calculate fine for overdue books

    Args:
        due_date: Due date in YYYY-MM-DD format
        return_date: Actual return date in YYYY-MM-DD format
        fine_per_day: Fine amount per day

    Returns:
        Fine amount
    """
    due_dt = datetime.strptime(due_date, "%Y-%m-%d")
    return_dt = datetime.strptime(return_date, "%Y-%m-%d")

    if return_dt <= due_dt:
        return 0.0

    days_overdue = (return_dt - due_dt).days
    return round(days_overdue * fine_per_day, 2)


def calculate_overdue_days(due_date: str, current_date: Optional[str] = None) -> int:
    """
    Calculate number of overdue days

    Args:
        due_date: Due date in YYYY-MM-DD format
        current_date: Current date (defaults to today)

    Returns:
        Number of overdue days (0 if not overdue)
    """
    due_dt = datetime.strptime(due_date, "%Y-%m-%d")

    if current_date:
        current_dt = datetime.strptime(current_date, "%Y-%m-%d")
    else:
        current_dt = datetime.now()

    if current_dt <= due_dt:
        return 0

    return (current_dt - due_dt).days


def get_book_availability(book: Dict[str, Any], issued_count: int) -> Dict[str, Any]:
    """
    Get book availability status

    Args:
        book: Book document
        issued_count: Number of currently issued copies

    Returns:
        Availability information
    """
    total_copies = book.get("total_copies", 0)
    available_copies = total_copies - issued_count

    return {
        "book_id": book.get("book_id"),
        "title": book.get("title"),
        "total_copies": total_copies,
        "issued_copies": issued_count,
        "available_copies": available_copies,
        "is_available": available_copies > 0
    }


def validate_bulk_books(records: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Validate multiple book records for bulk insertion

    Args:
        records: List of book record dictionaries

    Returns:
        Tuple of (valid_records, invalid_records_with_errors)
    """
    valid = []
    invalid = []

    for idx, record in enumerate(records):
        is_valid, error_msg = validate_book_data(record)
        if is_valid:
            # Add book_id if not present
            if "book_id" not in record:
                record["book_id"] = generate_book_id()
            valid.append(record)
        else:
            invalid.append({
                "index": idx,
                "record": record,
                "error": error_msg
            })

    return valid, invalid

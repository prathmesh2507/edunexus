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


def get_library_statistics(mongo_db) -> Dict[str, Any]:
    """
    Get comprehensive library statistics

    Args:
        mongo_db: MongoDB database instance

    Returns:
        Library statistics
    """
    stats = {
        "total_books": mongo_db.books.count_documents({"is_active": True}),
        "total_unique_titles": len(mongo_db.books.distinct("title", {"is_active": True})),
        "currently_issued": mongo_db.book_issues.count_documents({"status": "Issued"}),
        "overdue_books": 0,
        "total_fines_pending": 0.0,
        "books_by_category": {}
    }

    # Count overdue books
    current_date = datetime.now().strftime("%Y-%m-%d")
    issued_books = list(mongo_db.book_issues.find({"status": "Issued"}))

    for issue in issued_books:
        if calculate_overdue_days(issue.get("due_date", current_date)) > 0:
            stats["overdue_books"] += 1

    # Calculate total pending fines
    fines = list(mongo_db.book_fines.find({"status": "Pending"}))
    stats["total_fines_pending"] = round(sum(f.get("amount", 0) for f in fines), 2)

    # Books by category
    categories = mongo_db.books.distinct("category", {"is_active": True})
    for category in categories:
        count = mongo_db.books.count_documents({"category": category, "is_active": True})
        stats["books_by_category"][category] = count

    return stats


def get_student_issue_history(student_id: str, mongo_db) -> Dict[str, Any]:
    """
    Get complete issue history for a student

    Args:
        student_id: Student identifier
        mongo_db: MongoDB database instance

    Returns:
        Student's issue history with statistics
    """
    all_issues = list(mongo_db.book_issues.find(
        {"student_id": student_id},
        {"_id": 0}
    ).sort("issue_date", -1))

    currently_issued = [i for i in all_issues if i.get("status") == "Issued"]
    returned = [i for i in all_issues if i.get("status") == "Returned"]

    # Calculate overdue count
    current_date = datetime.now().strftime("%Y-%m-%d")
    overdue = [
        i for i in currently_issued
        if calculate_overdue_days(i.get("due_date", current_date)) > 0
    ]

    # Get fines
    fines = list(mongo_db.book_fines.find({"student_id": student_id}))
    total_fines = sum(f.get("amount", 0) for f in fines)
    pending_fines = sum(f.get("amount", 0) for f in fines if f.get("status") == "Pending")

    return {
        "student_id": student_id,
        "total_books_issued": len(all_issues),
        "currently_issued": len(currently_issued),
        "books_returned": len(returned),
        "overdue_books": len(overdue),
        "total_fines": round(total_fines, 2),
        "pending_fines": round(pending_fines, 2),
        "issue_history": all_issues[:20],  # Last 20 records
        "overdue_details": overdue
    }


def can_issue_book(student_id: str, mongo_db, max_books: int = 3) -> tuple[bool, Optional[str]]:
    """
    Check if student can issue more books

    Args:
        student_id: Student identifier
        mongo_db: MongoDB database instance
        max_books: Maximum books allowed per student

    Returns:
        Tuple of (can_issue, reason_if_not)
    """
    # Check current issued count
    current_issued = mongo_db.book_issues.count_documents({
        "student_id": student_id,
        "status": "Issued"
    })

    if current_issued >= max_books:
        return False, f"Maximum {max_books} books limit reached. Please return a book first."

    # Check for overdue books
    current_date = datetime.now().strftime("%Y-%m-%d")
    issued_books = list(mongo_db.book_issues.find({
        "student_id": student_id,
        "status": "Issued"
    }))

    for issue in issued_books:
        if calculate_overdue_days(issue.get("due_date", current_date)) > 0:
            return False, "You have overdue books. Please return them first."

    # Check for pending fines
    pending_fines = mongo_db.book_fines.count_documents({
        "student_id": student_id,
        "status": "Pending"
    })

    if pending_fines > 0:
        return False, "You have pending fines. Please clear them first."

    return True, None


def search_books(query: str, mongo_db, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """
    Search books by title, author, or ISBN

    Args:
        query: Search query string
        mongo_db: MongoDB database instance
        filters: Additional filters (category, availability, etc.)

    Returns:
        List of matching books
    """
    regex_query = {"$regex": query, "$options": "i"}

    search_conditions = {
        "$or": [
            {"title": regex_query},
            {"author": regex_query},
            {"isbn": regex_query},
            {"book_id": regex_query}
        ]
    }

    # Apply additional filters
    if filters:
        if filters.get("category"):
            search_conditions["category"] = filters["category"]

    books = list(mongo_db.books.find(search_conditions, {"_id": 0}).limit(50))

    # Add availability info
    for book in books:
        issued_count = mongo_db.book_issues.count_documents({
            "book_id": book.get("book_id"),
            "status": "Issued"
        })
        book["availability"] = get_book_availability(book, issued_count)

    return books


def get_popular_books(mongo_db, limit: int = 10) -> List[Dict[str, Any]]:
    """
    Get most issued/popular books

    Args:
        mongo_db: MongoDB database instance
        limit: Number of books to return

    Returns:
        List of popular books with issue counts
    """
    pipeline = [
        {"$group": {
            "_id": "$book_id",
            "issue_count": {"$sum": 1}
        }},
        {"$sort": {"issue_count": -1}},
        {"$limit": limit}
    ]

    popular = list(mongo_db.book_issues.aggregate(pipeline))

    result = []
    for item in popular:
        book = mongo_db.books.find_one({"book_id": item["_id"]}, {"_id": 0})
        if book:
            book["total_issues"] = item["issue_count"]
            result.append(book)

    return result


def get_overdue_report(mongo_db) -> List[Dict[str, Any]]:
    """
    Generate report of all overdue books

    Args:
        mongo_db: MongoDB database instance

    Returns:
        List of overdue book records with student info
    """
    current_date = datetime.now().strftime("%Y-%m-%d")
    issued_books = list(mongo_db.book_issues.find({"status": "Issued"}))

    overdue = []
    for issue in issued_books:
        days_overdue = calculate_overdue_days(issue.get("due_date", current_date))
        if days_overdue > 0:
            # Get student info
            student = mongo_db.users.find_one(
                {"user_id": issue.get("student_id")},
                {"_id": 0, "full_name": 1, "email": 1}
            )

            # Get book info
            book = mongo_db.books.find_one(
                {"book_id": issue.get("book_id")},
                {"_id": 0, "title": 1, "author": 1}
            )

            overdue.append({
                "issue_id": str(issue.get("_id")),
                "student_id": issue.get("student_id"),
                "student_name": student.get("full_name") if student else "Unknown",
                "student_email": student.get("email") if student else "N/A",
                "book_id": issue.get("book_id"),
                "book_title": book.get("title") if book else "Unknown",
                "book_author": book.get("author") if book else "Unknown",
                "issue_date": issue.get("issue_date"),
                "due_date": issue.get("due_date"),
                "days_overdue": days_overdue,
                "estimated_fine": calculate_fine(issue.get("due_date"), current_date)
            })

    # Sort by days overdue (highest first)
    overdue.sort(key=lambda x: x["days_overdue"], reverse=True)

    return overdue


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

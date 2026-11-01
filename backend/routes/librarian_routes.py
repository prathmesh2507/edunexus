# routes/librarian_routes.py
"""
Librarian Routes - Complete library management endpoints
"""

from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta
from bson import ObjectId
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch

<<<<<<< HEAD
from extensions import limiter, mongo
=======
from extensions import mongo, limiter
>>>>>>> d37af55a6e65b90a7120bd3bd0d783082491f8f2
from middleware.auth_middleware import role_required
from models.library_model import (
    validate_book_data, validate_issue_data, generate_book_id,
    calculate_due_date, calculate_fine, calculate_overdue_days,
    get_book_availability, get_library_statistics, get_student_issue_history,
    can_issue_book, search_books, get_popular_books, get_overdue_report
)
from utils.validators import sanitize_input
from utils.helper import success_response, error_response, paginate_results
import re

librarian_bp = Blueprint("librarian_bp", __name__)


# --------------------------
# 1️⃣ Librarian Dashboard
# --------------------------
@librarian_bp.route("/dashboard", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def librarian_dashboard():
    """Get librarian dashboard with statistics"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    stats = get_library_statistics(mongo.db)

    recent_issues = list(mongo.db.book_issues.find({}).sort("issued_at", -1).limit(10))
    recent_activities = []
    for issue in recent_issues:
        student = mongo.db.users.find_one(
            {"user_id": issue.get("student_id")}, {"_id": 0, "full_name": 1}
        ) or {}
        book = mongo.db.books.find_one(
            {"book_id": issue.get("book_id")}, {"_id": 0, "title": 1}
        ) or {}
        is_returned = issue.get("status") == "Returned"
        recent_activities.append({
            "student_name": student.get("full_name", "Unknown"),
            "book_title": book.get("title", "Unknown"),
            "action": "return" if is_returned else "issue",
            "date": issue.get("return_date") if is_returned else issue.get("issue_date"),
            "status": issue.get("status"),
        })

    start_date = (datetime.utcnow() - timedelta(days=27)).date()
    weekly = {}
    for issue in mongo.db.book_issues.find(
        {"issue_date": {"$gte": start_date.strftime("%Y-%m-%d")}},
        {"issue_date": 1, "return_date": 1},
    ):
        try:
            issue_day = datetime.strptime(issue["issue_date"], "%Y-%m-%d").date()
            week = (issue_day - start_date).days // 7
            weekly.setdefault(week, {"issued": 0, "returned": 0})["issued"] += 1
            if issue.get("return_date"):
                return_day = datetime.strptime(issue["return_date"], "%Y-%m-%d").date()
                if return_day >= start_date:
                    return_week = min((return_day - start_date).days // 7, 3)
                    weekly.setdefault(return_week, {"issued": 0, "returned": 0})["returned"] += 1
        except (KeyError, TypeError, ValueError):
            continue
    labels = [
        f"{(start_date + timedelta(days=index * 7)).strftime('%b %d')}"
        for index in range(4)
    ]
    popular = get_popular_books(mongo.db, 5)
    overdue = get_overdue_report(mongo.db)
    total_books = stats.get("total_books", 0)

    return jsonify({
        "status": "ok",
        "dashboard": {
            "librarian_id": librarian_id,
            "statistics": stats,
            "recent_activities": recent_activities,
            "overdue_books": overdue,
            "popular_books": {
                "labels": [book.get("title", "Untitled") for book in popular],
                "values": [book.get("total_issues", 0) for book in popular],
            },
            "issue_return_trend": {
                "labels": labels,
                "issued": [weekly.get(index, {}).get("issued", 0) for index in range(4)],
                "returned": [weekly.get(index, {}).get("returned", 0) for index in range(4)],
            },
        }
    }), 200


# --------------------------
# 2️⃣ Add New Book
# --------------------------
@librarian_bp.route("/books/add", methods=["POST"])
@jwt_required()
@role_required("Librarian")
@limiter.limit("20 per minute")
def add_book():
    """Add new book to library"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    data = request.get_json() or {}

    # Validate book data
    is_valid, error_msg = validate_book_data(data)
    if not is_valid:
        return jsonify(error_response(error_msg)), 400

    # Generate book ID
    book_id = generate_book_id()

    # Create book record
    book = {
        "book_id": book_id,
        "title": sanitize_input(data["title"]),
        "author": sanitize_input(data["author"]),
        "isbn": sanitize_input(data.get("isbn", "")),
        "category": sanitize_input(data["category"]),
        "publisher": sanitize_input(data.get("publisher", "")),
        "publication_year": data.get("publication_year"),
        "edition": data.get("edition", "1st"),
        "language": data.get("language", "English"),
        "total_copies": int(data.get("total_copies", 1)),
        "available_copies": int(data.get("total_copies", 1)),
        "location": sanitize_input(data.get("location", "")),
        "description": sanitize_input(data.get("description", "")),
        "added_by": librarian_id,
        "added_at": datetime.utcnow(),
        "is_active": True
    }

    mongo.db.books.insert_one(book)

    # Log activity
    mongo.db.logs.insert_one({
        "action": f"Book added: {book['title']}",
        "by": librarian_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(
        data={"book_id": book_id},
        message="Book added successfully"
    )), 201


# --------------------------
# 3️⃣ Update Book
# --------------------------
@librarian_bp.route("/books/update/<book_id>", methods=["PUT"])
@jwt_required()
@role_required("Librarian")
def update_book(book_id):
    """Update book information"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    data = request.get_json() or {}

    # Check if book exists
    book = mongo.db.books.find_one({"book_id": book_id})
    if not book:
        return jsonify(error_response("Book not found")), 404

    # Update fields
    update_fields = {}
    allowed_fields = ["title", "author", "isbn", "category", "publisher",
                     "publication_year", "edition", "language", "location",
                     "description", "total_copies"]

    for field in allowed_fields:
        if field in data:
            if field in ["title", "author", "category", "publisher", "location", "description"]:
                update_fields[field] = sanitize_input(data[field])
            else:
                update_fields[field] = data[field]

    if not update_fields:
        return jsonify(error_response("No valid fields to update")), 400
    if "total_copies" in update_fields:
        try:
            total_copies = int(update_fields["total_copies"])
        except (TypeError, ValueError):
            return jsonify(error_response("total_copies must be a whole number")), 400
        issued_count = mongo.db.book_issues.count_documents({
            "book_id": book_id,
            "status": "Issued",
        })
        if total_copies < issued_count:
            return jsonify(error_response("Total copies cannot be lower than the number currently issued")), 400
        update_fields["total_copies"] = total_copies
        update_fields["available_copies"] = total_copies - issued_count

    update_fields["updated_at"] = datetime.utcnow()
    update_fields["updated_by"] = librarian_id

    mongo.db.books.update_one(
        {"book_id": book_id},
        {"$set": update_fields}
    )

    mongo.db.logs.insert_one({
        "action": f"Book updated: {book_id}",
        "by": librarian_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(message="Book updated successfully")), 200


# --------------------------
# 4️⃣ Delete Book
# --------------------------
@librarian_bp.route("/books/delete/<book_id>", methods=["DELETE"])
@jwt_required()
@role_required("Librarian")
def delete_book(book_id):
    """Soft delete book (mark as inactive)"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    # Check if book has active issues
    active_issues = mongo.db.book_issues.count_documents({
        "book_id": book_id,
        "status": "Issued"
    })

    if active_issues > 0:
        return jsonify(error_response(
            f"Cannot delete book. {active_issues} copies are currently issued."
        )), 400

    # Soft delete
    result = mongo.db.books.update_one(
        {"book_id": book_id},
        {"$set": {"is_active": False, "deleted_at": datetime.utcnow()}}
    )

    if result.matched_count == 0:
        return jsonify(error_response("Book not found")), 404

    mongo.db.logs.insert_one({
        "action": f"Book deleted: {book_id}",
        "by": librarian_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(message="Book deleted successfully")), 200


# --------------------------
# 5️⃣ Search Books
# --------------------------
@librarian_bp.route("/books/search", methods=["GET"])
@jwt_required()
@role_required("Librarian", "Teacher", "Student")
def search_books_route():
    """Search books by title, author, ISBN, or category"""
    query = request.args.get("q", "").strip()
    category = request.args.get("category")
    page = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 20))

    if not query and not category:
        return jsonify(error_response("Search query or category required")), 400

    filters = {}
    if category:
        filters["category"] = category

    if query:
        books = search_books(query, mongo.db, filters)
    else:
        # Category only filter
        books = list(mongo.db.books.find(
            {"category": category, "is_active": True},
            {"_id": 0}
        ))

    # Paginate results
    paginated = paginate_results(books, page, per_page)

    return jsonify(success_response(data=paginated)), 200


# --------------------------
# 6️⃣ Get All Books
# --------------------------
@librarian_bp.route("/books", methods=["GET"])
@jwt_required()
@role_required("Librarian", "Teacher", "Student")
def get_all_books():
    """Get all active books with pagination"""
    page = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 20))
    category = request.args.get("category")

    query = {"is_active": True}
    if category:
        query["category"] = category

    books = list(mongo.db.books.find(query, {"_id": 0}))

    # Add availability info
    for book in books:
        issued_count = mongo.db.book_issues.count_documents({
            "book_id": book.get("book_id"),
            "status": "Issued"
        })
        book["availability"] = get_book_availability(book, issued_count)
        book["available_copies"] = book["availability"]["available_copies"]

    paginated = paginate_results(books, page, per_page)

    return jsonify(success_response(data=paginated)), 200


@librarian_bp.route("/students/search", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def search_students_for_issue():
    query = request.args.get("q", "").strip()
    if len(query) < 2:
        return jsonify(error_response("Search term must contain at least two characters")), 400
    pattern = re.escape(query)
    students = list(mongo.db.users.find(
        {
            "role": "Student",
            "$or": [
                {"full_name": {"$regex": pattern, "$options": "i"}},
                {"roll_number": {"$regex": pattern, "$options": "i"}},
                {"email": {"$regex": pattern, "$options": "i"}},
            ],
        },
        {"_id": 0, "user_id": 1, "full_name": 1, "roll_number": 1, "email": 1},
    ).limit(25))
    for student in students:
        student["student_id"] = student.pop("user_id")
    return jsonify(students), 200


@librarian_bp.route("/active-issues", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def list_active_issues():
    issues = list(mongo.db.book_issues.find(
        {"status": "Issued"}
    ).sort("issue_date", -1).limit(200))
    result = []
    for issue in issues:
        student = mongo.db.users.find_one(
            {"user_id": issue.get("student_id")},
            {"_id": 0, "full_name": 1, "roll_number": 1},
        ) or {}
        book = mongo.db.books.find_one(
            {"book_id": issue.get("book_id")},
            {"_id": 0, "title": 1},
        ) or {}
        result.append({
            "issue_id": str(issue["_id"]),
            "student_id": issue.get("student_id"),
            "student_name": student.get("full_name", "Unknown"),
            "book_id": issue.get("book_id"),
            "book_title": book.get("title", "Unknown"),
            "issue_date": issue.get("issue_date"),
            "due_date": issue.get("due_date"),
            "status": issue.get("status"),
        })
    return jsonify(result), 200


@librarian_bp.route("/issue-details/<issue_id>", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def get_issue_details(issue_id):
    if not ObjectId.is_valid(issue_id):
        return jsonify(error_response("Invalid issue ID")), 400
    issue = mongo.db.book_issues.find_one({"_id": ObjectId(issue_id)})
    if not issue:
        return jsonify(error_response("Issue not found")), 404
    student = mongo.db.users.find_one(
        {"user_id": issue.get("student_id")},
        {"_id": 0, "full_name": 1},
    ) or {}
    book = mongo.db.books.find_one(
        {"book_id": issue.get("book_id")},
        {"_id": 0, "title": 1},
    ) or {}
    days_overdue = calculate_overdue_days(issue.get("due_date", datetime.utcnow().strftime("%Y-%m-%d")))
    return jsonify({
        "issue_id": str(issue["_id"]),
        "student_name": student.get("full_name", "Unknown"),
        "book_title": book.get("title", "Unknown"),
        "issue_date": issue.get("issue_date"),
        "due_date": issue.get("due_date"),
        "days_overdue": days_overdue,
        "fine": calculate_fine(
            issue.get("due_date", datetime.utcnow().strftime("%Y-%m-%d")),
            datetime.utcnow().strftime("%Y-%m-%d"),
        ) if days_overdue else 0,
    }), 200


# --------------------------
# 7️⃣ Issue Book to Student
# --------------------------
@librarian_bp.route("/books/issue", methods=["POST"])
@jwt_required()
@role_required("Librarian")
@limiter.limit("30 per minute")
def issue_book():
    """Issue book to student"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    data = request.get_json() or {}
    data["issue_date"] = data.get("issue_date", datetime.utcnow().strftime("%Y-%m-%d"))

    # Validate issue data
    is_valid, error_msg = validate_issue_data(data)
    if not is_valid:
        return jsonify(error_response(error_msg)), 400

    book_id = data["book_id"]
    student_id = data["student_id"]

    student = mongo.db.users.find_one(
        {"user_id": student_id, "role": "Student"}, {"_id": 0, "user_id": 1}
    )
    if not student:
        return jsonify(error_response("Student not found")), 404

    # Check if book exists and is available
    book = mongo.db.books.find_one({"book_id": book_id, "is_active": True})
    if not book:
        return jsonify(error_response("Book not found")), 404

    issued_count = mongo.db.book_issues.count_documents({
        "book_id": book_id,
        "status": "Issued"
    })

    if issued_count >= book.get("total_copies", 0):
        return jsonify(error_response("No copies available for this book")), 400

    # Check if student can issue book
    can_issue, reason = can_issue_book(student_id, mongo.db)
    if not can_issue:
        return jsonify(error_response(reason)), 400

    # Calculate due date
    due_date = data.get("due_date") or calculate_due_date(data["issue_date"], days=14)
    try:
        due_date_value = datetime.strptime(due_date, "%Y-%m-%d")
        issue_date_value = datetime.strptime(data["issue_date"], "%Y-%m-%d")
    except (TypeError, ValueError):
        return jsonify(error_response("Due date must be in YYYY-MM-DD format")), 400
    if due_date_value < issue_date_value:
        return jsonify(error_response("Due date cannot be before issue date")), 400

    # Create issue record
    issue_record = {
        "book_id": book_id,
        "student_id": student_id,
        "issue_date": data["issue_date"],
        "due_date": due_date,
        "status": "Issued",
        "issued_by": librarian_id,
        "issued_at": datetime.utcnow()
    }

    result = mongo.db.book_issues.insert_one(issue_record)

    # Update available copies
    mongo.db.books.update_one(
        {"book_id": book_id},
        {"$inc": {"available_copies": -1}}
    )

    mongo.db.logs.insert_one({
        "action": f"Book issued: {book_id} to {student_id}",
        "by": librarian_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(
        data={"issue_id": str(result.inserted_id), "due_date": due_date},
        message="Book issued successfully"
    )), 201


# --------------------------
# 8️⃣ Return Book
# --------------------------
@librarian_bp.route("/books/return", methods=["POST"])
@jwt_required()
@role_required("Librarian")
@limiter.limit("30 per minute")
def return_book():
    """Return issued book"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    data = request.get_json() or {}
    issue_id = data.get("issue_id")
    return_date = data.get("return_date", datetime.utcnow().strftime("%Y-%m-%d"))

    if not issue_id:
        return jsonify(error_response("issue_id is required")), 400

    # Find issue record
    try:
        issue = mongo.db.book_issues.find_one({"_id": ObjectId(issue_id)})
    except:
        return jsonify(error_response("Invalid issue_id")), 400

    if not issue:
        return jsonify(error_response("Issue record not found")), 404

    if issue.get("status") != "Issued":
        return jsonify(error_response("Book already returned")), 400

    # Calculate fine if overdue
    fine_amount = calculate_fine(issue["due_date"], return_date)

    # Update issue record
    mongo.db.book_issues.update_one(
        {"_id": ObjectId(issue_id)},
        {"$set": {
            "status": "Returned",
            "return_date": return_date,
            "returned_at": datetime.utcnow(),
            "returned_to": librarian_id,
            "fine_amount": fine_amount
        }}
    )

    # Update available copies
    mongo.db.books.update_one(
        {"book_id": issue["book_id"]},
        {"$inc": {"available_copies": 1}}
    )

    # Create fine record if applicable
    if fine_amount > 0:
        mongo.db.book_fines.insert_one({
            "issue_id": issue_id,
            "student_id": issue["student_id"],
            "book_id": issue["book_id"],
            "amount": fine_amount,
            "reason": "Late return",
            "status": "Pending",
            "created_at": datetime.utcnow()
        })

    mongo.db.logs.insert_one({
        "action": f"Book returned: {issue['book_id']} from {issue['student_id']}",
        "by": librarian_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(
        data={"fine_amount": fine_amount},
        message="Book returned successfully"
    )), 200


# --------------------------
# 9️⃣ Get Student Issue History
# --------------------------
@librarian_bp.route("/students/<student_id>/history", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def get_student_history(student_id):
    """Get complete issue history for a student"""
    history = get_student_issue_history(student_id, mongo.db)
    return jsonify(success_response(data=history)), 200


# --------------------------
# 🔟 Get Overdue Books
# --------------------------
@librarian_bp.route("/books/overdue", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def get_overdue_books():
    """Get all overdue books with student details"""
    overdue = get_overdue_report(mongo.db)
    return jsonify(success_response(data={"overdue_books": overdue})), 200


# --------------------------
# 1️⃣1️⃣ Get Popular Books
# --------------------------
@librarian_bp.route("/books/popular", methods=["GET"])
@jwt_required()
@role_required("Librarian", "Teacher", "Student")
def get_popular_books_route():
    """Get most issued/popular books"""
    limit = int(request.args.get("limit", 10))
    popular = get_popular_books(mongo.db, limit)
    return jsonify(success_response(data={"popular_books": popular})), 200


# --------------------------
# 1️⃣2️⃣ Get Book Categories
# --------------------------
@librarian_bp.route("/categories", methods=["GET"])
@jwt_required()
@role_required("Librarian", "Teacher", "Student")
def get_categories():
    """Get all book categories with counts"""
    categories = mongo.db.books.aggregate([
        {"$match": {"is_active": True}},
        {"$group": {
            "_id": "$category",
            "count": {"$sum": 1}
        }},
        {"$sort": {"count": -1}}
    ])

    result = [{"category": c["_id"], "count": c["count"]} for c in categories]
    return jsonify(success_response(data={"categories": result})), 200


# --------------------------
# 1️⃣3️⃣ Pay Fine
# --------------------------
@librarian_bp.route("/fines/pay", methods=["POST"])
@jwt_required()
@role_required("Librarian")
def pay_fine():
    """Mark fine as paid"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    data = request.get_json() or {}
    fine_id = data.get("fine_id")
    payment_method = data.get("payment_method", "cash")
    if payment_method not in {"cash", "card", "online"}:
        return jsonify(error_response("Unsupported payment method")), 400

    if not fine_id:
        return jsonify(error_response("fine_id is required")), 400

    if not ObjectId.is_valid(str(fine_id)):
        return jsonify(error_response("Invalid fine_id")), 400
    result = mongo.db.book_fines.update_one(
        {"_id": ObjectId(fine_id), "status": "Pending"},
        {"$set": {
            "status": "Paid",
            "paid_at": datetime.utcnow(),
            "paid_to": librarian_id,
            "payment_method": payment_method,
            "receipt_number": sanitize_input(data.get("receipt_number", "")),
            "notes": sanitize_input(data.get("notes", "")),
        }}
    )
    if result.matched_count == 0:
        return jsonify(error_response("Fine not found or already paid")), 404
    return jsonify(success_response(message="Fine paid successfully")), 200


# --------------------------
# 1️⃣4️⃣ Get All Fines
# --------------------------
@librarian_bp.route("/fines", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def get_all_fines():
    """Get all fines with filters"""
    status = request.args.get("status")  # Pending, Paid
    student_id = request.args.get("student_id")

    query = {}
    if status:
        query["status"] = status
    if student_id:
        query["student_id"] = student_id

    fines = list(mongo.db.book_fines.find(query).sort("created_at", -1))
    today = datetime.utcnow().strftime("%Y-%m-%d")
    for fine in fines:
        fine["fine_id"] = str(fine.pop("_id"))
        student = mongo.db.users.find_one(
            {"user_id": fine.get("student_id")},
            {"_id": 0, "full_name": 1, "email": 1, "roll_number": 1},
        ) or {}
        book = mongo.db.books.find_one(
            {"book_id": fine.get("book_id")},
            {"_id": 0, "title": 1, "author": 1},
        ) or {}
        issue = mongo.db.book_issues.find_one(
            {"_id": ObjectId(fine["issue_id"])}
        ) if ObjectId.is_valid(str(fine.get("issue_id", ""))) else None
        fine.update({
            "student_name": student.get("full_name", "Unknown"),
            "roll_number": student.get("roll_number", "N/A"),
            "book_title": book.get("title", "Unknown"),
            "fine_amount": fine.get("amount", 0),
            "issue_date": (issue or {}).get("issue_date"),
            "due_date": (issue or {}).get("due_date"),
            "days_overdue": calculate_overdue_days(
                (issue or {}).get("due_date", today),
                (issue or {}).get("return_date", today),
            ),
            "payment_date": fine.get("paid_at"),
        })
    outstanding = [fine for fine in fines if fine.get("status") == "Pending"]
    paid_today = [
        fine for fine in fines
        if fine.get("status") == "Paid"
        and isinstance(fine.get("paid_at"), datetime)
        and fine["paid_at"].date() == datetime.utcnow().date()
    ]
    return jsonify(success_response(data={
        "fines": fines,
        "outstanding_fines": outstanding,
        "payment_history": [fine for fine in fines if fine.get("status") == "Paid"],
        "total_outstanding": round(sum(fine.get("amount", 0) for fine in outstanding), 2),
        "collected_today": round(sum(fine.get("amount", 0) for fine in paid_today), 2),
        "students_with_fines": len({fine.get("student_id") for fine in outstanding}),
    })), 200


@librarian_bp.route("/reports/data/<report_type>", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def library_report_data(report_type):
    allowed = {"issue_return", "popular_books", "overdue", "student_activity", "category_wise"}
    if report_type not in allowed:
        return jsonify(error_response("Unsupported report type")), 404
    try:
        days = int(request.args.get("days", 30))
    except (TypeError, ValueError):
        return jsonify(error_response("days must be a positive integer")), 400
    if days < 1 or days > 3650:
        return jsonify(error_response("days must be between 1 and 3650")), 400

    start_date = (datetime.utcnow() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    issues = list(mongo.db.book_issues.find(
        {"issue_date": {"$gte": start_date}}, {"_id": 0}
    ))
    returns = list(mongo.db.book_issues.find(
        {"return_date": {"$gte": start_date}}, {"_id": 0}
    ))
    active_count = mongo.db.book_issues.count_documents({"status": "Issued"})
    overdue_books = get_overdue_report(mongo.db)
    summary = {
        "total_issues": len(issues),
        "total_returns": len(returns),
        "active_issues": active_count,
        "overdue_books": len(overdue_books),
    }

    if report_type == "issue_return":
        bucket_count = min(4, days)
        bucket_days = max(1, (days + bucket_count - 1) // bucket_count)
        labels = []
        issue_values = [0] * bucket_count
        return_values = [0] * bucket_count
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        for index in range(bucket_count):
            labels.append((start + timedelta(days=index * bucket_days)).strftime("%b %d"))
        for records, date_field, target in (
            (issues, "issue_date", issue_values),
            (returns, "return_date", return_values),
        ):
            for issue in records:
                value = issue.get(date_field)
                if not value:
                    continue
                try:
                    offset = (datetime.strptime(value, "%Y-%m-%d").date() - start).days
                    bucket = min(max(offset // bucket_days, 0), bucket_count - 1)
                    target[bucket] += 1
                except (TypeError, ValueError):
                    continue
        overdue_values = [0] * bucket_count
        for overdue in overdue_books:
            try:
                offset = (
                    datetime.strptime(overdue.get("issue_date", ""), "%Y-%m-%d").date()
                    - start
                ).days
                bucket = min(max(offset // bucket_days, 0), bucket_count - 1)
                overdue_values[bucket] += 1
            except (TypeError, ValueError):
                continue
        table_data = [
            {"date": labels[index], "issues": issue_values[index],
             "returns": return_values[index], "overdue": overdue_values[index]}
            for index in range(bucket_count)
        ]
        data = {"labels": labels, "issues": issue_values, "returns": return_values, "table_data": table_data}
    elif report_type == "popular_books":
        book_counts = {}
        for issue in issues:
            book_id = issue.get("book_id")
            book_counts[book_id] = book_counts.get(book_id, 0) + 1
        books = []
        for book_id, issue_count in sorted(
            book_counts.items(), key=lambda item: item[1], reverse=True
        )[:10]:
            book = mongo.db.books.find_one({"book_id": book_id}, {"_id": 0}) or {}
            books.append({**book, "total_issues": issue_count})
        data = {
            "labels": [book.get("title", "Untitled") for book in books],
            "values": [book.get("total_issues", 0) for book in books],
            "books": [{
                "title": book.get("title", "Untitled"),
                "author": book.get("author", ""),
                "issue_count": book.get("total_issues", 0),
                "category": book.get("category", ""),
            } for book in books],
        }
    elif report_type == "overdue":
        buckets = {"1-7 Days": 0, "8-14 Days": 0, "15-30 Days": 0, "30+ Days": 0}
        for book in overdue_books:
            days_late = book.get("days_overdue", 0)
            label = "1-7 Days" if days_late <= 7 else "8-14 Days" if days_late <= 14 else "15-30 Days" if days_late <= 30 else "30+ Days"
            buckets[label] += 1
        data = {
            "labels": list(buckets),
            "values": list(buckets.values()),
            "overdue_books": [{
                "student_name": book.get("student_name", "Unknown"),
                "book_title": book.get("book_title", "Unknown"),
                "days_overdue": book.get("days_overdue", 0),
                "fine": book.get("estimated_fine", 0),
            } for book in overdue_books],
        }
    elif report_type == "student_activity":
        activity = {}
        for issue in issues:
            student_id = issue.get("student_id")
            row = activity.setdefault(student_id, {"issued": 0, "returned": 0, "holding": 0})
            row["issued"] += 1
            row["returned" if issue.get("status") == "Returned" else "holding"] += 1
        students = []
        for student_id, counts in activity.items():
            student = mongo.db.users.find_one(
                {"user_id": student_id}, {"_id": 0, "full_name": 1}
            ) or {}
            students.append({"name": student.get("full_name", "Unknown"), **counts})
        students.sort(key=lambda student: student["issued"], reverse=True)
        students = students[:10]
        data = {
            "labels": [student["name"] for student in students],
            "values": [student["issued"] for student in students],
            "students": students,
        }
    else:
        categories = list(mongo.db.books.aggregate([
            {"$match": {"is_active": True}},
            {"$group": {"_id": "$category", "total_books": {"$sum": 1}}},
            {"$sort": {"_id": 1}},
        ]))
        category_rows = []
        total_books = sum(item.get("total_books", 0) for item in categories)
        for category in categories:
            name = category.get("_id") or "Other"
            book_ids = [
                book.get("book_id")
                for book in mongo.db.books.find({"category": name}, {"_id": 0, "book_id": 1})
            ]
            total_issues = mongo.db.book_issues.count_documents({
                "book_id": {"$in": book_ids}, "issue_date": {"$gte": start_date}
            })
            count = category.get("total_books", 0)
            category_rows.append({
                "name": name, "total_books": count, "total_issues": total_issues,
                "percentage": round(count / total_books * 100, 2) if total_books else 0,
            })
        data = {
            "labels": [item["name"] for item in category_rows],
            "values": [item["total_books"] for item in category_rows],
            "categories": category_rows,
        }

    data["summary"] = summary
    return jsonify(success_response(data=data)), 200


# --------------------------
# 1️⃣5️⃣ Generate Library Report (PDF)
# --------------------------
@librarian_bp.route("/reports/library", methods=["GET"])
@jwt_required()
@role_required("Librarian")
def generate_library_report():
    """Generate comprehensive library report as PDF"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    stats = get_library_statistics(mongo.db)
    overdue = get_overdue_report(mongo.db)

    # Create PDF
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - inch

    # Title
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(inch, y, "EduNexus - Library Report")
    y -= 0.4 * inch

    # Date
    pdf.setFont("Helvetica", 11)
    pdf.drawString(inch, y, f"Generated on: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    y -= 0.4 * inch

    # Statistics
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(inch, y, "Library Statistics")
    y -= 0.3 * inch

    pdf.setFont("Helvetica", 11)
    pdf.drawString(inch, y, f"Total Books: {stats['total_books']}")
    y -= 0.25 * inch
    pdf.drawString(inch, y, f"Currently Issued: {stats['currently_issued']}")
    y -= 0.25 * inch
    pdf.drawString(inch, y, f"Overdue Books: {stats['overdue_books']}")
    y -= 0.25 * inch
    pdf.drawString(inch, y, f"Pending Fines: ₹{stats['total_fines_pending']}")
    y -= 0.5 * inch

    # Overdue books section
    if overdue:
        pdf.setFont("Helvetica-Bold", 13)
        pdf.drawString(inch, y, "Overdue Books")
        y -= 0.3 * inch

        pdf.setFont("Helvetica", 10)
        for item in overdue[:15]:  # First 15 overdue books
            text = f"{item['student_id']} - {item['book_title']} ({item['days_overdue']} days)"
            pdf.drawString(inch, y, text)
            y -= 0.2 * inch

            if y < inch:
                pdf.showPage()
                y = height - inch
                pdf.setFont("Helvetica", 10)

    pdf.save()
    buffer.seek(0)

    mongo.db.logs.insert_one({
        "action": "Library report generated",
        "by": librarian_id,
        "timestamp": datetime.utcnow()
    })

    return send_file(
        buffer,
        as_attachment=True,
        download_name="library_report.pdf",
        mimetype="application/pdf"
    )


# --------------------------
# 1️⃣6️⃣ Renew Book Issue
# --------------------------
@librarian_bp.route("/books/renew", methods=["POST"])
@jwt_required()
@role_required("Librarian")
def renew_book():
    """Renew book issue (extend due date)"""
    librarian_id = get_jwt_identity()
    librarian_id = librarian_id if isinstance(librarian_id, str) else librarian_id.get("user_id")

    data = request.get_json() or {}
    issue_id = data.get("issue_id")
    days_to_extend = int(data.get("days", 7))

    if not issue_id:
        return jsonify(error_response("issue_id is required")), 400

    try:
        issue = mongo.db.book_issues.find_one({"_id": ObjectId(issue_id)})
    except:
        return jsonify(error_response("Invalid issue_id")), 400

    if not issue or issue.get("status") != "Issued":
        return jsonify(error_response("Issue record not found or book already returned")), 404

    # Check if already overdue
    if calculate_overdue_days(issue["due_date"]) > 0:
        return jsonify(error_response("Cannot renew overdue books")), 400

    # Calculate new due date
    current_due = datetime.strptime(issue["due_date"], "%Y-%m-%d")
    new_due = current_due + timedelta(days=days_to_extend)
    new_due_str = new_due.strftime("%Y-%m-%d")

    # Update issue record
    mongo.db.book_issues.update_one(
        {"_id": ObjectId(issue_id)},
        {"$set": {
            "due_date": new_due_str,
            "renewed_at": datetime.utcnow(),
            "renewed_by": librarian_id
        }}
    )

    mongo.db.logs.insert_one({
        "action": f"Book renewed: {issue['book_id']}",
        "by": librarian_id,
        "timestamp": datetime.utcnow()
    })

    return jsonify(success_response(
        data={"new_due_date": new_due_str},
        message="Book renewed successfully"
    )), 200

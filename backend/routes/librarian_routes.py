# routes/librarian_routes.py
"""
Librarian Routes - Complete library management endpoints
"""

from flask import Blueprint, current_app, g, request, jsonify, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta
from bson import ObjectId
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch

from extensions import db, limiter, mongo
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


def _relational_librarian():
    if current_app.config.get("DATABASE_BACKEND") != "postgres":
        return None
    from models.relational import User

    librarian = db.session.get(User, getattr(g, "user_id", None))
    if (
        not librarian
        or librarian.role != "Librarian"
        or not librarian.organization_id
    ):
        return None
    return librarian


def _relational_library_student(organization_id, identifier):
    from uuid import UUID
    from models.relational import User

    query = User.query.filter_by(
        organization_id=organization_id,
        role="Student",
        is_active=True,
    )
    try:
        student = query.filter_by(id=UUID(str(identifier))).first()
    except ValueError:
        student = None
    return student or query.filter_by(public_id=str(identifier)).first()


def _relational_book_payload(book):
    from models.relational import LibraryLoan

    active_loans = LibraryLoan.query.filter_by(
        organization_id=book.organization_id,
        book_id=book.id,
        status="issued",
    ).count()
    details = dict(book.details or {})
    return {
        **details,
        "book_id": book.book_code,
        "title": book.title,
        "author": book.author or "",
        "isbn": book.isbn or "",
        "category": book.category or "",
        "total_copies": book.total_copies,
        "available_copies": book.available_copies,
        "is_active": book.is_active,
        "availability": get_book_availability(
            {
                "book_id": book.book_code,
                "title": book.title,
                "total_copies": book.total_copies,
            },
            active_loans,
        ),
        "created_at": book.created_at.isoformat() if book.created_at else None,
    }


def _relational_library_loan_payload(loan, student=None, book=None):
    return {
        "issue_id": str(loan.id),
        "student_id": student.public_id or str(student.id) if student else None,
        "student_name": student.full_name if student else "Unknown",
        "roll_number": (student.profile or {}).get("roll_number", "N/A")
        if student
        else "N/A",
        "book_id": book.book_code if book else None,
        "book_title": book.title if book else "Unknown",
        "issue_date": loan.issued_on.isoformat(),
        "due_date": loan.due_on.isoformat(),
        "return_date": loan.returned_on.isoformat() if loan.returned_on else None,
        "status": "Issued" if loan.status == "issued" else "Returned",
    }


def _relational_overdue_books(organization_id):
    from models.relational import LibraryBook, LibraryLoan, User

    today = datetime.utcnow().date()
    rows = (
        db.session.query(LibraryLoan, User, LibraryBook)
        .join(
            User,
            (User.id == LibraryLoan.student_id)
            & (User.organization_id == LibraryLoan.organization_id),
        )
        .join(
            LibraryBook,
            (LibraryBook.id == LibraryLoan.book_id)
            & (LibraryBook.organization_id == LibraryLoan.organization_id),
        )
        .filter(
            LibraryLoan.organization_id == organization_id,
            LibraryLoan.status == "issued",
            LibraryLoan.due_on < today,
        )
        .order_by(LibraryLoan.due_on)
        .all()
    )
    result = []
    for loan, student, book in rows:
        overdue_days = (today - loan.due_on).days
        result.append(
            {
                **_relational_library_loan_payload(loan, student, book),
                "days_overdue": overdue_days,
                "estimated_fine": calculate_fine(
                    loan.due_on.isoformat(), today.isoformat()
                ),
            }
        )
    return result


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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy import func
        from models.relational import LibraryBook, LibraryFine, LibraryLoan, User

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        organization_id = librarian.organization_id
        books = LibraryBook.query.filter_by(
            organization_id=organization_id,
            is_active=True,
        ).all()
        loans = LibraryLoan.query.filter_by(
            organization_id=organization_id,
            status="issued",
        ).order_by(LibraryLoan.created_at.desc()).all()
        fines = LibraryFine.query.filter_by(
            organization_id=organization_id,
            status="unpaid",
        ).all()
        overdue = _relational_overdue_books(organization_id)
        recent_loans = LibraryLoan.query.filter_by(
            organization_id=organization_id,
        ).order_by(LibraryLoan.created_at.desc()).limit(10).all()
        recent_activities = []
        for loan in recent_loans:
            student = db.session.get(User, loan.student_id)
            book = db.session.get(LibraryBook, loan.book_id)
            recent_activities.append(
                {
                    "student_name": student.full_name if student else "Unknown",
                    "book_title": book.title if book else "Unknown",
                    "action": "return" if loan.status == "returned" else "issue",
                    "date": (
                        loan.returned_on if loan.returned_on else loan.issued_on
                    ).isoformat(),
                    "status": "Returned" if loan.status == "returned" else "Issued",
                }
            )
        popular = (
            db.session.query(
                LibraryBook.title,
                func.count(LibraryLoan.id).label("total_issues"),
            )
            .join(
                LibraryLoan,
                (LibraryLoan.book_id == LibraryBook.id)
                & (LibraryLoan.organization_id == LibraryBook.organization_id),
            )
            .filter(
                LibraryBook.organization_id == organization_id,
                LibraryLoan.organization_id == organization_id,
            )
            .group_by(LibraryBook.id, LibraryBook.title)
            .order_by(func.count(LibraryLoan.id).desc(), LibraryBook.title)
            .limit(5)
            .all()
        )
        start_date = datetime.utcnow().date() - timedelta(days=27)
        issued_by_week = [0, 0, 0, 0]
        returned_by_week = [0, 0, 0, 0]
        trend_loans = LibraryLoan.query.filter(
            LibraryLoan.organization_id == organization_id,
            LibraryLoan.issued_on >= start_date,
        ).all()
        for loan in trend_loans:
            week = min((loan.issued_on - start_date).days // 7, 3)
            issued_by_week[week] += 1
            if loan.returned_on and loan.returned_on >= start_date:
                return_week = min((loan.returned_on - start_date).days // 7, 3)
                returned_by_week[return_week] += 1
        stats = {
            "total_books": len(books),
            "total_unique_titles": len({book.title for book in books}),
            "currently_issued": len(loans),
            "overdue_books": len(overdue),
            "total_fines_pending": round(
                sum(float(fine.amount) for fine in fines), 2
            ),
            "books_by_category": {
                category or "Other": sum(book.category == category for book in books)
                for category in {book.category for book in books}
            },
        }
        return jsonify(
            {
                "status": "ok",
                "dashboard": {
                    "librarian_id": librarian.public_id or str(librarian.id),
                    "statistics": stats,
                    "recent_activities": recent_activities,
                    "overdue_books": overdue,
                    "popular_books": {
                        "labels": [item.title for item in popular],
                        "values": [item.total_issues for item in popular],
                    },
                    "issue_return_trend": {
                        "labels": [
                            (start_date + timedelta(days=index * 7)).strftime("%b %d")
                            for index in range(4)
                        ],
                        "issued": issued_by_week,
                        "returned": returned_by_week,
                    },
                },
            }
        ), 200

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from models.relational import LibraryBook

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        book_id = generate_book_id()
        while LibraryBook.query.filter_by(
            organization_id=librarian.organization_id,
            book_code=book_id,
        ).first():
            book_id = generate_book_id()
        details = {
            key: book[key]
            for key in (
                "publisher",
                "publication_year",
                "edition",
                "language",
                "location",
                "description",
            )
        }
        relational_book = LibraryBook(
            organization_id=librarian.organization_id,
            book_code=book_id,
            isbn=book["isbn"] or None,
            title=book["title"],
            author=book["author"],
            category=book["category"],
            total_copies=book["total_copies"],
            available_copies=book["available_copies"],
            details=details,
        )
        try:
            db.session.add(relational_book)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(error_response("Book could not be added; retry the request")), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL library book creation failed")
            return jsonify(error_response("Book could not be added")), 500
        return jsonify(
            success_response(
                data={"book_id": book_id},
                message="Book added successfully",
            )
        ), 201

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy.exc import IntegrityError
        from models.relational import LibraryBook, LibraryLoan

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        book = LibraryBook.query.filter_by(
            organization_id=librarian.organization_id,
            book_code=book_id,
        ).first()
        if not book:
            return jsonify(error_response("Book not found")), 404
        allowed_fields = {
            "title",
            "author",
            "isbn",
            "category",
            "publisher",
            "publication_year",
            "edition",
            "language",
            "location",
            "description",
            "total_copies",
        }
        updates = {key: data[key] for key in allowed_fields if key in data}
        if not updates:
            return jsonify(error_response("No valid fields to update")), 400
        if "total_copies" in updates:
            try:
                total_copies = int(updates["total_copies"])
            except (TypeError, ValueError):
                return jsonify(error_response("total_copies must be a whole number")), 400
            issued_count = LibraryLoan.query.filter_by(
                organization_id=librarian.organization_id,
                book_id=book.id,
                status="issued",
            ).count()
            if total_copies < issued_count:
                return jsonify(
                    error_response(
                        "Total copies cannot be lower than the number currently issued"
                    )
                ), 400
            updates["total_copies"] = total_copies
            book.total_copies = total_copies
            book.available_copies = total_copies - issued_count
        details = dict(book.details or {})
        for key, value in updates.items():
            if key in {"title", "author", "category"}:
                setattr(book, key, sanitize_input(value))
            elif key == "isbn":
                book.isbn = sanitize_input(value) or None
            elif key != "total_copies":
                details[key] = sanitize_input(value) if isinstance(value, str) else value
        book.details = details
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(error_response("Book could not be updated")), 409
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL library book update failed")
            return jsonify(error_response("Book could not be updated")), 500
        return jsonify(success_response(message="Book updated successfully")), 200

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import LibraryBook, LibraryLoan

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        book = LibraryBook.query.filter_by(
            organization_id=librarian.organization_id,
            book_code=book_id,
        ).first()
        if not book:
            return jsonify(error_response("Book not found")), 404
        active_issues = LibraryLoan.query.filter_by(
            organization_id=librarian.organization_id,
            book_id=book.id,
            status="issued",
        ).count()
        if active_issues:
            return jsonify(
                error_response(
                    f"Cannot delete book. {active_issues} copies are currently issued."
                )
            ), 400
        book.is_active = False
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL library book deactivation failed")
            return jsonify(error_response("Book could not be deleted")), 500
        return jsonify(success_response(message="Book deleted successfully")), 200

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy import or_
        from models.relational import LibraryBook

        librarian = _relational_librarian()
        if not librarian:
            from extensions import db
            from models.relational import User

            user = db.session.get(User, getattr(g, "user_id", None))
            organization_id = user.organization_id if user else None
        else:
            organization_id = librarian.organization_id
        if not organization_id:
            return jsonify(error_response("User is not assigned to an organization")), 403
        books_query = LibraryBook.query.filter_by(
            organization_id=organization_id,
            is_active=True,
        )
        if category:
            books_query = books_query.filter(LibraryBook.category == category)
        if query:
            term = f"%{query}%"
            books_query = books_query.filter(
                or_(
                    LibraryBook.title.ilike(term),
                    LibraryBook.author.ilike(term),
                    LibraryBook.isbn.ilike(term),
                    LibraryBook.book_code.ilike(term),
                )
            )
        books = [
            _relational_book_payload(book)
            for book in books_query.order_by(LibraryBook.title).limit(500).all()
        ]
        return jsonify(
            success_response(data=paginate_results(books, page, per_page))
        ), 200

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import LibraryBook, User

        user = db.session.get(User, getattr(g, "user_id", None))
        if not user or not user.organization_id:
            return jsonify(error_response("User is not assigned to an organization")), 403
        query = LibraryBook.query.filter_by(
            organization_id=user.organization_id,
            is_active=True,
        )
        if category:
            query = query.filter_by(category=category)
        books = [
            _relational_book_payload(book)
            for book in query.order_by(LibraryBook.title).limit(500).all()
        ]
        return jsonify(
            success_response(data=paginate_results(books, page, per_page))
        ), 200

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
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy import or_
        from models.relational import User

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        pattern = f"%{query}%"
        students = User.query.filter(
            User.organization_id == librarian.organization_id,
            User.role == "Student",
            User.is_active.is_(True),
            or_(
                User.full_name.ilike(pattern),
                User.email.ilike(pattern),
                User.profile["roll_number"].as_string().ilike(pattern),
            ),
        ).order_by(User.full_name).limit(25).all()
        return jsonify(
            [
                {
                    "student_id": student.public_id or str(student.id),
                    "user_id": student.public_id or str(student.id),
                    "full_name": student.full_name,
                    "roll_number": (student.profile or {}).get("roll_number"),
                    "email": student.email,
                }
                for student in students
            ]
        ), 200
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
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import LibraryBook, LibraryLoan, User

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        rows = (
            db.session.query(LibraryLoan, User, LibraryBook)
            .join(
                User,
                (User.id == LibraryLoan.student_id)
                & (User.organization_id == LibraryLoan.organization_id),
            )
            .join(
                LibraryBook,
                (LibraryBook.id == LibraryLoan.book_id)
                & (LibraryBook.organization_id == LibraryLoan.organization_id),
            )
            .filter(
                LibraryLoan.organization_id == librarian.organization_id,
                LibraryLoan.status == "issued",
            )
            .order_by(LibraryLoan.issued_on.desc())
            .limit(200)
            .all()
        )
        return jsonify(
            [
                _relational_library_loan_payload(loan, student, book)
                for loan, student, book in rows
            ]
        ), 200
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
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from models.relational import LibraryBook, LibraryLoan, User

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        try:
            loan_uuid = UUID(str(issue_id))
        except ValueError:
            return jsonify(error_response("Invalid issue ID")), 400
        loan = LibraryLoan.query.filter_by(
            id=loan_uuid,
            organization_id=librarian.organization_id,
        ).first()
        if not loan:
            return jsonify(error_response("Issue not found")), 404
        student = db.session.get(User, loan.student_id)
        book = db.session.get(LibraryBook, loan.book_id)
        overdue_days = calculate_overdue_days(
            loan.due_on.isoformat(),
            datetime.utcnow().date().isoformat(),
        )
        return jsonify(
            {
                "issue_id": str(loan.id),
                "student_name": student.full_name if student else "Unknown",
                "book_title": book.title if book else "Unknown",
                "issue_date": loan.issued_on.isoformat(),
                "due_date": loan.due_on.isoformat(),
                "days_overdue": overdue_days,
                "fine": calculate_fine(
                    loan.due_on.isoformat(),
                    datetime.utcnow().date().isoformat(),
                )
                if overdue_days
                else 0,
            }
        ), 200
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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from decimal import Decimal
        from sqlalchemy import func
        from models.relational import LibraryBook, LibraryFine, LibraryLoan

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        student = _relational_library_student(
            librarian.organization_id,
            student_id,
        )
        if not student:
            return jsonify(error_response("Student not found")), 404
        book = LibraryBook.query.filter_by(
            organization_id=librarian.organization_id,
            book_code=book_id,
            is_active=True,
        ).with_for_update().first()
        if not book:
            return jsonify(error_response("Book not found")), 404
        if book.available_copies <= 0:
            return jsonify(error_response("No copies available for this book")), 400
        current_issues = LibraryLoan.query.filter_by(
            organization_id=librarian.organization_id,
            student_id=student.id,
            status="issued",
        ).all()
        if len(current_issues) >= 3:
            return jsonify(
                error_response(
                    "Maximum 3 books limit reached. Please return a book first."
                )
            ), 400
        today = datetime.utcnow().date()
        if any(loan.due_on < today for loan in current_issues):
            return jsonify(
                error_response("You have overdue books. Please return them first.")
            ), 400
        pending_fines = LibraryFine.query.filter_by(
            organization_id=librarian.organization_id,
            student_id=student.id,
            status="unpaid",
        ).count()
        if pending_fines:
            return jsonify(
                error_response("You have pending fines. Please clear them first.")
            ), 400
        try:
            issue_date = datetime.strptime(data["issue_date"], "%Y-%m-%d").date()
            due_date = datetime.strptime(
                data.get("due_date")
                or calculate_due_date(data["issue_date"], days=14),
                "%Y-%m-%d",
            ).date()
        except (TypeError, ValueError):
            return jsonify(error_response("Dates must use YYYY-MM-DD format")), 400
        if due_date < issue_date:
            return jsonify(error_response("Due date cannot be before issue date")), 400
        loan = LibraryLoan(
            organization_id=librarian.organization_id,
            book_id=book.id,
            student_id=student.id,
            issued_by_id=librarian.id,
            issued_on=issue_date,
            due_on=due_date,
            status="issued",
        )
        book.available_copies -= 1
        try:
            db.session.add(loan)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL book issue could not be recorded")
            return jsonify(error_response("Book could not be issued")), 500
        return jsonify(
            success_response(
                data={"issue_id": str(loan.id), "due_date": due_date.isoformat()},
                message="Book issued successfully",
            )
        ), 201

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from decimal import Decimal
        from uuid import UUID
        from models.relational import LibraryBook, LibraryFine, LibraryLoan

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        try:
            loan_uuid = UUID(str(issue_id))
            return_day = datetime.strptime(return_date, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return jsonify(error_response("Invalid issue_id or return_date")), 400
        loan = LibraryLoan.query.filter_by(
            id=loan_uuid,
            organization_id=librarian.organization_id,
        ).with_for_update().first()
        if not loan:
            return jsonify(error_response("Issue record not found")), 404
        if loan.status != "issued":
            return jsonify(error_response("Book already returned")), 400
        if return_day < loan.issued_on:
            return jsonify(error_response("Return date cannot be before issue date")), 400
        fine_amount = calculate_fine(loan.due_on.isoformat(), return_day.isoformat())
        book = LibraryBook.query.filter_by(
            id=loan.book_id,
            organization_id=librarian.organization_id,
        ).with_for_update().first()
        if not book:
            return jsonify(error_response("Book record not found")), 404
        loan.status = "returned"
        loan.returned_on = return_day
        book.available_copies = min(book.total_copies, book.available_copies + 1)
        if fine_amount > 0:
            db.session.add(
                LibraryFine(
                    organization_id=librarian.organization_id,
                    loan_id=loan.id,
                    student_id=loan.student_id,
                    amount=Decimal(str(fine_amount)),
                    status="unpaid",
                    details={"reason": "Late return"},
                )
            )
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL book return could not be recorded")
            return jsonify(error_response("Book could not be returned")), 500
        return jsonify(
            success_response(
                data={"fine_amount": fine_amount},
                message="Book returned successfully",
            )
        ), 200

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
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import LibraryBook, LibraryFine, LibraryLoan

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        student = _relational_library_student(
            librarian.organization_id,
            student_id,
        )
        if not student:
            return jsonify(error_response("Student not found")), 404
        loans = LibraryLoan.query.filter_by(
            organization_id=librarian.organization_id,
            student_id=student.id,
        ).order_by(LibraryLoan.issued_on.desc()).all()
        fines = LibraryFine.query.filter_by(
            organization_id=librarian.organization_id,
            student_id=student.id,
        ).all()
        current = [loan for loan in loans if loan.status == "issued"]
        returned = [loan for loan in loans if loan.status == "returned"]
        today = datetime.utcnow().date()
        overdue = [loan for loan in current if loan.due_on < today]
        history = []
        for loan in loans[:20]:
            book = db.session.get(LibraryBook, loan.book_id)
            history.append(_relational_library_loan_payload(loan, student, book))
        payload = {
            "student_id": student.public_id or str(student.id),
            "total_books_issued": len(loans),
            "currently_issued": len(current),
            "books_returned": len(returned),
            "overdue_books": len(overdue),
            "total_fines": round(sum(float(fine.amount) for fine in fines), 2),
            "pending_fines": round(
                sum(
                    float(fine.amount)
                    for fine in fines
                    if fine.status == "unpaid"
                ),
                2,
            ),
            "issue_history": history,
            "overdue_details": [
                _relational_library_loan_payload(
                    loan,
                    student,
                    db.session.get(LibraryBook, loan.book_id),
                )
                for loan in overdue
            ],
        }
        return jsonify(success_response(data=payload)), 200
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
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        return jsonify(
            success_response(
                data={"overdue_books": _relational_overdue_books(librarian.organization_id)}
            )
        ), 200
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
    try:
        limit = int(request.args.get("limit", 10))
    except (TypeError, ValueError):
        return jsonify(error_response("limit must be a positive integer")), 400
    if limit < 1 or limit > 100:
        return jsonify(error_response("limit must be between 1 and 100")), 400
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy import func
        from models.relational import LibraryBook, LibraryLoan

        organization_id = getattr(g, "organization_id", None)
        if not organization_id:
            return jsonify(error_response("User is not assigned to an organization")), 403
        popular = (
            db.session.query(
                LibraryBook,
                func.count(LibraryLoan.id).label("total_issues"),
            )
            .join(
                LibraryLoan,
                (LibraryLoan.book_id == LibraryBook.id)
                & (LibraryLoan.organization_id == LibraryBook.organization_id),
            )
            .filter(
                LibraryBook.organization_id == organization_id,
                LibraryLoan.organization_id == organization_id,
            )
            .group_by(LibraryBook.id)
            .order_by(func.count(LibraryLoan.id).desc(), LibraryBook.title)
            .limit(limit)
            .all()
        )
        return jsonify(
            success_response(
                data={
                    "popular_books": [
                        {
                            **_relational_book_payload(book),
                            "total_issues": count,
                        }
                        for book, count in popular
                    ]
                }
            )
        ), 200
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
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from sqlalchemy import func
        from models.relational import LibraryBook

        organization_id = getattr(g, "organization_id", None)
        if not organization_id:
            return jsonify(error_response("User is not assigned to an organization")), 403
        categories = (
            db.session.query(
                LibraryBook.category,
                func.count(LibraryBook.id).label("count"),
            )
            .filter(
                LibraryBook.organization_id == organization_id,
                LibraryBook.is_active.is_(True),
            )
            .group_by(LibraryBook.category)
            .order_by(func.count(LibraryBook.id).desc())
            .all()
        )
        result = [
            {"category": category, "count": count}
            for category, count in categories
        ]
        return jsonify(
            success_response(data={"categories": result})
        ), 200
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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from models.relational import LibraryFine

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        try:
            fine_uuid = UUID(str(fine_id))
        except ValueError:
            return jsonify(error_response("Invalid fine_id")), 400
        fine = LibraryFine.query.filter_by(
            id=fine_uuid,
            organization_id=librarian.organization_id,
            status="unpaid",
        ).with_for_update().first()
        if not fine:
            return jsonify(error_response("Fine not found or already paid")), 404
        details = dict(fine.details or {})
        details.update(
            {
                "payment_method": payment_method,
                "receipt_number": sanitize_input(data.get("receipt_number", "")),
                "notes": sanitize_input(data.get("notes", "")),
                "paid_by": librarian.public_id or str(librarian.id),
            }
        )
        fine.status = "paid"
        fine.paid_at = datetime.utcnow()
        fine.payment_reference = details["receipt_number"] or None
        fine.details = details
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL fine payment could not be recorded")
            return jsonify(error_response("Fine could not be paid")), 500
        return jsonify(success_response(message="Fine paid successfully")), 200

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import LibraryBook, LibraryFine, LibraryLoan, User

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        query = LibraryFine.query.filter_by(
            organization_id=librarian.organization_id,
        )
        if status:
            normalized_status = {
                "pending": "unpaid",
                "paid": "paid",
                "waived": "waived",
                "unpaid": "unpaid",
            }.get(status.lower())
            if not normalized_status:
                return jsonify(error_response("Unsupported fine status")), 400
            query = query.filter_by(status=normalized_status)
        student = (
            _relational_library_student(librarian.organization_id, student_id)
            if student_id
            else None
        )
        if student_id and not student:
            return jsonify(error_response("Student not found")), 404
        if student:
            query = query.filter_by(student_id=student.id)
        fines = query.order_by(LibraryFine.created_at.desc()).all()
        payload = []
        today = datetime.utcnow().date()
        for fine in fines:
            fine_student = db.session.get(User, fine.student_id)
            loan = db.session.get(LibraryLoan, fine.loan_id)
            book = db.session.get(LibraryBook, loan.book_id) if loan else None
            overdue_days = (
                calculate_overdue_days(
                    loan.due_on.isoformat(),
                    (loan.returned_on or today).isoformat(),
                )
                if loan
                else 0
            )
            payload.append(
                {
                    "fine_id": str(fine.id),
                    "student_id": fine_student.public_id
                    or str(fine_student.id)
                    if fine_student
                    else None,
                    "student_name": fine_student.full_name
                    if fine_student
                    else "Unknown",
                    "roll_number": (fine_student.profile or {}).get("roll_number", "N/A")
                    if fine_student
                    else "N/A",
                    "book_id": book.book_code if book else None,
                    "book_title": book.title if book else "Unknown",
                    "book_author": book.author if book else "",
                    "amount": float(fine.amount),
                    "fine_amount": float(fine.amount),
                    "status": "Pending"
                    if fine.status == "unpaid"
                    else fine.status.capitalize(),
                    "created_at": fine.created_at.isoformat()
                    if fine.created_at
                    else None,
                    "paid_at": fine.paid_at.isoformat() if fine.paid_at else None,
                    "payment_date": fine.paid_at.isoformat()
                    if fine.paid_at
                    else None,
                    "issue_date": loan.issued_on.isoformat() if loan else None,
                    "due_date": loan.due_on.isoformat() if loan else None,
                    "days_overdue": overdue_days,
                    **(fine.details or {}),
                }
            )
        outstanding = [fine for fine in payload if fine["status"] == "Pending"]
        paid = [fine for fine in payload if fine["status"] == "Paid"]
        collected_today = sum(
            float(fine["amount"])
            for fine in paid
            if fine.get("paid_at")
            and fine["paid_at"][:10] == today.isoformat()
        )
        return jsonify(
            success_response(
                data={
                    "fines": payload,
                    "outstanding_fines": outstanding,
                    "payment_history": paid,
                    "total_outstanding": round(
                        sum(float(fine["amount"]) for fine in outstanding), 2
                    ),
                    "collected_today": round(collected_today, 2),
                    "students_with_fines": len(
                        {fine["student_id"] for fine in outstanding}
                    ),
                }
            )
        ), 200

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
    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from collections import defaultdict
        from models.relational import LibraryBook, LibraryLoan, User

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        organization_id = librarian.organization_id
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        loans = LibraryLoan.query.filter_by(
            organization_id=organization_id,
        ).all()
        recent_issues = [loan for loan in loans if loan.issued_on >= start]
        recent_returns = [
            loan for loan in loans if loan.returned_on and loan.returned_on >= start
        ]
        active_count = sum(loan.status == "issued" for loan in loans)
        overdue_books = _relational_overdue_books(organization_id)
        summary = {
            "total_issues": len(recent_issues),
            "total_returns": len(recent_returns),
            "active_issues": active_count,
            "overdue_books": len(overdue_books),
        }
        if report_type == "issue_return":
            bucket_count = min(4, days)
            bucket_days = max(1, (days + bucket_count - 1) // bucket_count)
            labels = [
                (start + timedelta(days=index * bucket_days)).strftime("%b %d")
                for index in range(bucket_count)
            ]
            issue_values = [0] * bucket_count
            return_values = [0] * bucket_count
            overdue_values = [0] * bucket_count
            for loan in recent_issues:
                bucket = min(
                    max((loan.issued_on - start).days // bucket_days, 0),
                    bucket_count - 1,
                )
                issue_values[bucket] += 1
            for loan in recent_returns:
                bucket = min(
                    max((loan.returned_on - start).days // bucket_days, 0),
                    bucket_count - 1,
                )
                return_values[bucket] += 1
            for overdue in overdue_books:
                try:
                    issue_date = datetime.strptime(
                        overdue["issue_date"], "%Y-%m-%d"
                    ).date()
                except (KeyError, TypeError, ValueError):
                    continue
                bucket = min(
                    max((issue_date - start).days // bucket_days, 0),
                    bucket_count - 1,
                )
                overdue_values[bucket] += 1
            data = {
                "labels": labels,
                "issues": issue_values,
                "returns": return_values,
                "table_data": [
                    {
                        "date": labels[index],
                        "issues": issue_values[index],
                        "returns": return_values[index],
                        "overdue": overdue_values[index],
                    }
                    for index in range(bucket_count)
                ],
            }
        elif report_type == "popular_books":
            counts = defaultdict(int)
            for loan in recent_issues:
                counts[loan.book_id] += 1
            popular = []
            for book_id, issue_count in sorted(
                counts.items(), key=lambda item: (-item[1], str(item[0]))
            )[:10]:
                book = db.session.get(LibraryBook, book_id)
                if book:
                    popular.append(
                        {
                            "title": book.title,
                            "author": book.author or "",
                            "issue_count": issue_count,
                            "category": book.category or "",
                        }
                    )
            data = {
                "labels": [book["title"] for book in popular],
                "values": [book["issue_count"] for book in popular],
                "books": popular,
            }
        elif report_type == "overdue":
            buckets = {"1-7 Days": 0, "8-14 Days": 0, "15-30 Days": 0, "30+ Days": 0}
            for item in overdue_books:
                late_days = item["days_overdue"]
                label = (
                    "1-7 Days"
                    if late_days <= 7
                    else "8-14 Days"
                    if late_days <= 14
                    else "15-30 Days"
                    if late_days <= 30
                    else "30+ Days"
                )
                buckets[label] += 1
            data = {
                "labels": list(buckets),
                "values": list(buckets.values()),
                "overdue_books": [
                    {
                        "student_name": item["student_name"],
                        "book_title": item["book_title"],
                        "days_overdue": item["days_overdue"],
                        "fine": item["estimated_fine"],
                    }
                    for item in overdue_books
                ],
            }
        elif report_type == "student_activity":
            activity = defaultdict(lambda: {"issued": 0, "returned": 0, "holding": 0})
            for loan in recent_issues:
                counts = activity[loan.student_id]
                counts["issued"] += 1
                counts["returned" if loan.status == "returned" else "holding"] += 1
            students = []
            for student_id, counts in activity.items():
                student = db.session.get(User, student_id)
                students.append(
                    {
                        "name": student.full_name if student else "Unknown",
                        **counts,
                    }
                )
            students.sort(key=lambda student: student["issued"], reverse=True)
            students = students[:10]
            data = {
                "labels": [student["name"] for student in students],
                "values": [student["issued"] for student in students],
                "students": students,
            }
        else:
            books = LibraryBook.query.filter_by(
                organization_id=organization_id,
                is_active=True,
            ).all()
            counts = defaultdict(int)
            for book in books:
                counts[book.category or "Other"] += 1
            total_books = sum(counts.values())
            issues_by_category = defaultdict(int)
            for loan in recent_issues:
                book = db.session.get(LibraryBook, loan.book_id)
                if book:
                    issues_by_category[book.category or "Other"] += 1
            categories = [
                {
                    "name": name,
                    "total_books": count,
                    "total_issues": issues_by_category[name],
                    "percentage": round(count / total_books * 100, 2)
                    if total_books
                    else 0,
                }
                for name, count in sorted(counts.items())
            ]
            data = {
                "labels": [item["name"] for item in categories],
                "values": [item["total_books"] for item in categories],
                "categories": categories,
            }
        data["summary"] = summary
        return jsonify(success_response(data=data)), 200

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from models.relational import LibraryBook, LibraryFine, LibraryLoan

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        books = LibraryBook.query.filter_by(
            organization_id=librarian.organization_id,
            is_active=True,
        ).all()
        active_loans = LibraryLoan.query.filter_by(
            organization_id=librarian.organization_id,
            status="issued",
        ).all()
        pending_fines = LibraryFine.query.filter_by(
            organization_id=librarian.organization_id,
            status="unpaid",
        ).all()
        overdue = _relational_overdue_books(librarian.organization_id)
        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        y = A4[1] - inch
        pdf.setFont("Helvetica-Bold", 16)
        pdf.drawString(inch, y, "EduNexus - Library Report")
        y -= 0.4 * inch
        pdf.setFont("Helvetica", 11)
        pdf.drawString(
            inch,
            y,
            f"Generated on: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        )
        y -= 0.4 * inch
        pdf.setFont("Helvetica-Bold", 13)
        pdf.drawString(inch, y, "Library Statistics")
        y -= 0.3 * inch
        pdf.setFont("Helvetica", 11)
        for label, value in (
            ("Total Books", len(books)),
            ("Currently Issued", len(active_loans)),
            ("Overdue Books", len(overdue)),
            (
                "Pending Fines",
                f"{sum(float(fine.amount) for fine in pending_fines):.2f}",
            ),
        ):
            pdf.drawString(inch, y, f"{label}: {value}")
            y -= 0.25 * inch
        if overdue:
            y -= 0.25 * inch
            pdf.setFont("Helvetica-Bold", 13)
            pdf.drawString(inch, y, "Overdue Books")
            y -= 0.3 * inch
            pdf.setFont("Helvetica", 10)
            for item in overdue[:15]:
                pdf.drawString(
                    inch,
                    y,
                    f"{item['student_id']} - {item['book_title']} "
                    f"({item['days_overdue']} days)",
                )
                y -= 0.2 * inch
                if y < inch:
                    pdf.showPage()
                    y = A4[1] - inch
                    pdf.setFont("Helvetica", 10)
        pdf.save()
        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name="library_report.pdf",
            mimetype="application/pdf",
        )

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

    if current_app.config.get("DATABASE_BACKEND") == "postgres":
        from uuid import UUID
        from models.relational import LibraryLoan

        librarian = _relational_librarian()
        if not librarian:
            return jsonify(error_response("Librarian not found")), 404
        try:
            loan_uuid = UUID(str(issue_id))
            extension_days = int(data.get("days", 7))
        except (TypeError, ValueError):
            return jsonify(error_response("issue_id and days must be valid")), 400
        if not 1 <= extension_days <= 365:
            return jsonify(error_response("days must be between 1 and 365")), 400
        loan = LibraryLoan.query.filter_by(
            id=loan_uuid,
            organization_id=librarian.organization_id,
            status="issued",
        ).with_for_update().first()
        if not loan:
            return jsonify(
                error_response("Issue record not found or book already returned")
            ), 404
        if loan.due_on < datetime.utcnow().date():
            return jsonify(error_response("Cannot renew overdue books")), 400
        loan.due_on += timedelta(days=extension_days)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("PostgreSQL book renewal failed")
            return jsonify(error_response("Book could not be renewed")), 500
        return jsonify(
            success_response(
                data={"new_due_date": loan.due_on.isoformat()},
                message="Book renewed successfully",
            )
        ), 200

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

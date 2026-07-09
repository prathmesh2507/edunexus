# utils/file_handler.py
"""
File Handler - Utilities for file upload, validation, and storage
"""

import os
import hashlib
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple
from werkzeug.utils import secure_filename
from werkzeug.datastructures import FileStorage


# Allowed file extensions by category
ALLOWED_EXTENSIONS = {
    'document': {'pdf', 'doc', 'docx', 'txt', 'odt', 'rtf'},
    'image': {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'svg', 'webp'},
    'spreadsheet': {'xls', 'xlsx', 'csv', 'ods'},
    'presentation': {'ppt', 'pptx', 'odp'},
    'archive': {'zip', 'rar', '7z', 'tar', 'gz'},
    'video': {'mp4', 'avi', 'mov', 'wmv', 'flv', 'mkv'},
    'audio': {'mp3', 'wav', 'ogg', 'flac', 'm4a'}
}

# Maximum file sizes (in bytes)
MAX_FILE_SIZES = {
    'document': 10 * 1024 * 1024,      # 10 MB
    'image': 5 * 1024 * 1024,          # 5 MB
    'spreadsheet': 10 * 1024 * 1024,   # 10 MB
    'presentation': 20 * 1024 * 1024,  # 20 MB
    'archive': 50 * 1024 * 1024,       # 50 MB
    'video': 100 * 1024 * 1024,        # 100 MB
    'audio': 20 * 1024 * 1024          # 20 MB
}


def get_file_extension(filename: str) -> str:
    """
    Get file extension from filename

    Args:
        filename: Name of the file

    Returns:
        File extension (lowercase, without dot)
    """
    if '.' not in filename:
        return ''
    return filename.rsplit('.', 1)[1].lower()


def get_file_category(filename: str) -> Optional[str]:
    """
    Determine file category based on extension

    Args:
        filename: Name of the file

    Returns:
        Category name or None if not recognized
    """
    extension = get_file_extension(filename)

    for category, extensions in ALLOWED_EXTENSIONS.items():
        if extension in extensions:
            return category

    return None


def is_allowed_file(filename: str, allowed_categories: Optional[List[str]] = None) -> bool:
    """
    Check if file extension is allowed

    Args:
        filename: Name of the file
        allowed_categories: List of allowed categories (None = all categories)

    Returns:
        True if file is allowed
    """
    extension = get_file_extension(filename)

    if not extension:
        return False

    if allowed_categories:
        for category in allowed_categories:
            if category in ALLOWED_EXTENSIONS and extension in ALLOWED_EXTENSIONS[category]:
                return True
        return False

    # Check all categories
    for extensions in ALLOWED_EXTENSIONS.values():
        if extension in extensions:
            return True

    return False


def validate_file_size(file: FileStorage, max_size: Optional[int] = None) -> Tuple[bool, Optional[str]]:
    """
    Validate file size

    Args:
        file: Uploaded file object
        max_size: Maximum size in bytes (None = use category default)

    Returns:
        Tuple of (is_valid, error_message)
    """
    # Get file size
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)  # Reset file pointer

    # Determine max size
    if max_size is None:
        category = get_file_category(file.filename)
        max_size = MAX_FILE_SIZES.get(category, 10 * 1024 * 1024)  # Default 10 MB

    if file_size > max_size:
        max_mb = max_size / (1024 * 1024)
        return False, f"File size exceeds maximum allowed size of {max_mb:.1f} MB"

    if file_size == 0:
        return False, "File is empty"

    return True, None


def generate_unique_filename(original_filename: str, user_id: str) -> str:
    """
    Generate unique filename to prevent collisions

    Args:
        original_filename: Original uploaded filename
        user_id: User identifier

    Returns:
        Unique filename
    """
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    extension = get_file_extension(original_filename)
    base_name = secure_filename(original_filename.rsplit('.', 1)[0])

    # Create hash for uniqueness
    hash_input = f"{user_id}_{timestamp}_{original_filename}".encode('utf-8')
    file_hash = hashlib.md5(hash_input).hexdigest()[:8]

    return f"{base_name}_{timestamp}_{file_hash}.{extension}"


def calculate_file_hash(file: FileStorage) -> str:
    """
    Calculate MD5 hash of file content

    Args:
        file: Uploaded file object

    Returns:
        MD5 hash string
    """
    md5_hash = hashlib.md5()
    file.seek(0)

    # Read file in chunks
    for chunk in iter(lambda: file.read(4096), b""):
        md5_hash.update(chunk)

    file.seek(0)  # Reset file pointer
    return md5_hash.hexdigest()


def sanitize_filename(filename: str) -> str:
    """
    Sanitize filename for safe storage

    Args:
        filename: Original filename

    Returns:
        Sanitized filename
    """
    # Use werkzeug's secure_filename
    safe_name = secure_filename(filename)

    # Additional sanitization
    safe_name = safe_name.replace(' ', '_')
    safe_name = ''.join(c for c in safe_name if c.isalnum() or c in ('_', '.', '-'))

    return safe_name


def get_file_metadata(file: FileStorage, user_id: str, category: Optional[str] = None) -> Dict[str, Any]:
    """
    Extract file metadata

    Args:
        file: Uploaded file object
        user_id: User who uploaded the file
        category: File category (optional)

    Returns:
        Dictionary with file metadata
    """
    # Get file size
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)

    extension = get_file_extension(file.filename)
    if category is None:
        category = get_file_category(file.filename)

    return {
        "original_filename": file.filename,
        "sanitized_filename": sanitize_filename(file.filename),
        "extension": extension,
        "category": category,
        "size_bytes": file_size,
        "size_mb": round(file_size / (1024 * 1024), 2),
        "content_type": file.content_type,
        "uploaded_by": user_id,
        "uploaded_at": datetime.utcnow(),
        "file_hash": calculate_file_hash(file)
    }


def validate_file_upload(file: FileStorage, allowed_categories: Optional[List[str]] = None,
                        max_size: Optional[int] = None) -> Tuple[bool, Optional[str]]:
    """
    Comprehensive file upload validation

    Args:
        file: Uploaded file object
        allowed_categories: List of allowed file categories
        max_size: Maximum file size in bytes

    Returns:
        Tuple of (is_valid, error_message)
    """
    # Check if file exists
    if not file or not file.filename:
        return False, "No file provided"

    # Check filename
    if file.filename == '':
        return False, "Empty filename"

    # Check file extension
    if not is_allowed_file(file.filename, allowed_categories):
        allowed = []
        if allowed_categories:
            for cat in allowed_categories:
                if cat in ALLOWED_EXTENSIONS:
                    allowed.extend(ALLOWED_EXTENSIONS[cat])
        else:
            for exts in ALLOWED_EXTENSIONS.values():
                allowed.extend(exts)
        return False, f"File type not allowed. Allowed types: {', '.join(sorted(set(allowed)))}"

    # Check file size
    is_valid, error = validate_file_size(file, max_size)
    if not is_valid:
        return False, error

    return True, None


def create_file_record(file: FileStorage, user_id: str, resource_type: str,
                      related_id: Optional[str] = None, description: Optional[str] = None) -> Dict[str, Any]:
    """
    Create complete file record for database storage

    Args:
        file: Uploaded file object
        user_id: User who uploaded
        resource_type: Type of resource (e.g., 'course_material', 'assignment', 'notes')
        related_id: ID of related entity (course_id, assignment_id, etc.)
        description: File description

    Returns:
        File record dictionary
    """
    metadata = get_file_metadata(file, user_id)
    unique_filename = generate_unique_filename(file.filename, user_id)

    return {
        "file_id": hashlib.md5(unique_filename.encode()).hexdigest()[:16],
        "unique_filename": unique_filename,
        "original_filename": metadata["original_filename"],
        "extension": metadata["extension"],
        "category": metadata["category"],
        "size_bytes": metadata["size_bytes"],
        "size_mb": metadata["size_mb"],
        "content_type": metadata["content_type"],
        "file_hash": metadata["file_hash"],
        "resource_type": resource_type,
        "related_id": related_id,
        "description": description or "",
        "uploaded_by": user_id,
        "uploaded_at": metadata["uploaded_at"],
        "download_count": 0,
        "is_active": True
    }


def get_safe_file_path(base_dir: str, filename: str) -> str:
    """
    Get safe file path preventing directory traversal

    Args:
        base_dir: Base directory for file storage
        filename: Filename

    Returns:
        Safe absolute file path
    """
    safe_name = secure_filename(filename)
    file_path = os.path.join(base_dir, safe_name)

    # Ensure path is within base directory
    if not os.path.abspath(file_path).startswith(os.path.abspath(base_dir)):
        raise ValueError("Invalid file path detected")

    return file_path


def organize_by_date(base_dir: str, filename: str) -> str:
    """
    Organize files by upload date (year/month/day structure)

    Args:
        base_dir: Base directory for file storage
        filename: Filename

    Returns:
        Organized file path
    """
    now = datetime.utcnow()
    year = now.strftime("%Y")
    month = now.strftime("%m")
    day = now.strftime("%d")

    dir_path = os.path.join(base_dir, year, month, day)
    return os.path.join(dir_path, secure_filename(filename))


def get_file_icon(filename: str) -> str:
    """
    Get appropriate icon name for file type (for frontend)

    Args:
        filename: Filename

    Returns:
        Icon identifier string
    """
    category = get_file_category(filename)

    icons = {
        'document': 'file-text',
        'image': 'file-image',
        'spreadsheet': 'file-spreadsheet',
        'presentation': 'file-presentation',
        'archive': 'file-archive',
        'video': 'file-video',
        'audio': 'file-audio'
    }

    return icons.get(category, 'file')


def format_file_size(size_bytes: int) -> str:
    """
    Format file size in human-readable format

    Args:
        size_bytes: File size in bytes

    Returns:
        Formatted size string (e.g., "2.5 MB")
    """
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"

import logging
import os

from pymongo.errors import DuplicateKeyError

from backend.database import users_collection
from backend.security import hash_password, verify_password

logger = logging.getLogger(__name__)


def seed_data() -> None:
    users_collection.update_many({"role": "super_admin"}, {"$set": {"role": "admin"}})
    admin_user = users_collection.find_one({"username": "admin"})
    production = os.getenv("APP_ENV", "development").strip().lower() == "production"
    initial_password = os.getenv("ADMIN_INITIAL_PASSWORD", "").strip()
    default_password_in_use = bool(
        admin_user and any(
            verify_password(password, admin_user["password_hash"])
            for password in ("Admin@123", "Admin@1234567")
        )
    )
    manager_username = os.getenv("MANAGER_USERNAME", "manager").strip() or "manager"
    manager_password = os.getenv("MANAGER_INITIAL_PASSWORD", "Manager@123").strip()
    if users_collection.find_one({"username": manager_username}) is None:
        users_collection.insert_one({
            "username": manager_username,
            "email": os.getenv("MANAGER_EMAIL", f"{manager_username}@vanphongso.vn").strip(),
            "full_name": "Quản lý NexusOffice",
            "password_hash": hash_password(manager_password),
            "role": "manager",
            "phone": os.getenv("MANAGER_PHONE"),
            "position": "Quản lý",
            "company": "Văn phòng số",
            "department": "Ban điều hành",
        })
    if os.getenv("DEMO_RESET_PASSWORDS", "").strip().lower() in {"1", "true", "yes"}:
        users_collection.update_one(
            {"username": "admin"},
            {"$set": {"password_hash": hash_password(initial_password or "Admin@1234567")}},
        )
        users_collection.update_one(
            {"username": manager_username},
            {"$set": {"password_hash": hash_password(manager_password)}},
        )
        logger.info("Demo account passwords reset.")
    if admin_user and not (production and default_password_in_use):
        return
    if production and (
        len(initial_password) < 12
        or "replace_with" in initial_password.lower()
    ):
        raise RuntimeError(
            "Production cần ADMIN_INITIAL_PASSWORD dài ít nhất 12 ký tự, không chứa "
            "replace_with, để tạo admin hoặc thay mật khẩu admin mặc định."
        )

    if admin_user:
        # Only replace the default hash we read; preserve concurrent password changes.
        users_collection.update_one(
            {"_id": admin_user["_id"], "password_hash": admin_user["password_hash"]},
            {"$set": {"password_hash": hash_password(initial_password)}},
        )
        current_admin = users_collection.find_one({"_id": admin_user["_id"]})
        if current_admin is None:
            raise RuntimeError("Chưa thể thay mật khẩu admin mặc định; hãy khởi động lại ứng dụng.")
        if (
            verify_password("Admin@123", current_admin["password_hash"])
            or verify_password("Admin@1234567", current_admin["password_hash"])
        ) and not verify_password(initial_password, current_admin["password_hash"]):
            raise RuntimeError("Chưa thể thay mật khẩu admin mặc định; hãy khởi động lại ứng dụng.")
        logger.info("Replaced the default admin password for production.")
        return

    admin_user = {
        "username": "admin",
        "email": "admin@vanphongso.vn",
        "full_name": "Quản Trị Viên",
        "password_hash": hash_password(initial_password or "Admin@1234567"),
        "role": "admin",
        "phone": "0900000000",
        "position": "Quản trị viên",
        "company": "Văn phòng số",
        "department": "Phòng Công Nghệ Thông Tin",
    }
    try:
        users_collection.insert_one(admin_user)
    except DuplicateKeyError:
        if users_collection.find_one({"username": "admin"}) is None:
            raise
    logger.info("Initial seed data created.")


if __name__ == "__main__":
    seed_data()

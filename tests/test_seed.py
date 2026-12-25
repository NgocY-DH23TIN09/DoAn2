from unittest.mock import Mock

import pytest

from backend import seed
from backend.security import hash_password, verify_password


@pytest.fixture
def users(monkeypatch):
    collection = Mock()
    collection.find_one.return_value = None
    monkeypatch.setattr(seed, "users_collection", collection)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ADMIN_INITIAL_PASSWORD", "Production-secret-456!")
    monkeypatch.delenv("DEMO_RESET_PASSWORDS", raising=False)
    return collection


def existing_admin(users, password):
    admin = {"_id": "admin-id", "username": "admin", "password_hash": hash_password(password)}
    users.find_one.return_value = admin
    return admin


def test_production_replaces_default_password_once(users):
    admin = existing_admin(users, "Admin@123")
    old_hash = admin["password_hash"]

    def update(query, change):
        assert query == {"_id": admin["_id"], "password_hash": old_hash}
        admin.update(change["$set"])

    users.update_one.side_effect = update
    seed.seed_data()
    assert verify_password("Production-secret-456!", admin["password_hash"])
    assert not verify_password("Admin@123", admin["password_hash"])
    seed.seed_data()
    users.update_one.assert_called_once()
    users.insert_one.assert_not_called()


@pytest.mark.parametrize("password", ["", "Admin@123", "short", "replace_with_a_real_password"])
@pytest.mark.parametrize("has_default_admin", [False, True])
def test_production_requires_valid_initial_password(users, monkeypatch, password, has_default_admin):
    if has_default_admin:
        existing_admin(users, "Admin@123")
    monkeypatch.setenv("ADMIN_INITIAL_PASSWORD", password)
    with pytest.raises(RuntimeError, match="ADMIN_INITIAL_PASSWORD"):
        seed.seed_data()
    users.update_one.assert_not_called()
    assert all(
        call.args[0].get("username") != "admin"
        for call in users.insert_one.call_args_list
    )


def test_production_preserves_custom_password(users, monkeypatch):
    existing_admin(users, "Already-changed-789!")
    monkeypatch.delenv("ADMIN_INITIAL_PASSWORD")
    seed.seed_data()
    users.update_one.assert_not_called()
    users.insert_one.assert_not_called()


def test_production_creates_admin(users):
    seed.seed_data()
    admin = users.insert_one.call_args.args[0]
    assert admin["username"] == "admin"
    assert verify_password("Production-secret-456!", admin["password_hash"])


def test_failed_password_migration_blocks_startup(users):
    existing_admin(users, "Admin@123")
    with pytest.raises(RuntimeError, match="Chưa thể thay"):
        seed.seed_data()


def test_migration_preserves_concurrent_password_change(users):
    admin = existing_admin(users, "Admin@123")
    concurrent_hash = hash_password("Concurrent-password-789!")

    def concurrent_update(query, change):
        admin["password_hash"] = concurrent_hash

    users.update_one.side_effect = concurrent_update
    seed.seed_data()
    assert admin["password_hash"] == concurrent_hash


def test_development_preserves_default_admin(users, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    existing_admin(users, "Admin@123")
    seed.seed_data()
    users.update_one.assert_not_called()


def test_development_creates_default_admin(users, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("ADMIN_INITIAL_PASSWORD")
    seed.seed_data()
    assert verify_password("Admin@1234567", users.insert_one.call_args.args[0]["password_hash"])

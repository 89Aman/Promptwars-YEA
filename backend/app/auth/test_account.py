"""Idempotent startup provisioning for the single empty evaluator test account."""

from app.auth.security import hash_password
from app.models.auth import UserPublic
from app.storage.factory import AnyRepository

TEST_EVALUATOR_EMAIL = "evaluator@yearreview.app"
TEST_EVALUATOR_PASSWORD = "ReviewTest!2026"
TEST_EVALUATOR_DISPLAY_NAME = "Evaluator"


async def ensure_test_evaluator_account(repo: AnyRepository) -> UserPublic:
    """Ensure the single empty test evaluator account and starter workspace exist."""
    user = await repo.get_user_by_email(TEST_EVALUATOR_EMAIL)
    if user is None:
        user = await repo.create_user(
            email=TEST_EVALUATOR_EMAIL,
            display_name=TEST_EVALUATOR_DISPLAY_NAME,
            role="member",
            password_hash=hash_password(TEST_EVALUATOR_PASSWORD),
            is_demo_account=False,
        )

    workspaces = await repo.list_workspaces_for_user(user.id)
    if not workspaces:
        await repo.create_workspace(
            owner_user_id=user.id,
            name="My 2026 Review",
            workspace_type="personal",
            year=2026,
            is_demo=False,
        )

    return user

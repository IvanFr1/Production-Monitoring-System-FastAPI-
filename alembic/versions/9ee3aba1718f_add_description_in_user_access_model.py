"""add description in user_access model

Revision ID: 9ee3aba1718f
Revises: 14071d758534
Create Date: 2025-12-12 20:56:22.944028

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9ee3aba1718f'
down_revision: Union[str, Sequence[str], None] = '14071d758534'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass

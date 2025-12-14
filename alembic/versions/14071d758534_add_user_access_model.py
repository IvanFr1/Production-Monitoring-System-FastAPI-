"""add user access model

Revision ID: 14071d758534
Revises: 12a66cf6f790
Create Date: 2025-12-07 21:12:29.888768

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '14071d758534'
down_revision: Union[str, Sequence[str], None] = '12a66cf6f790'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass

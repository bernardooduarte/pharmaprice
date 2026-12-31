"""PMC de todas as aliquotas e marca de preco demonstrativo

Revision ID: e7f8a9b0c123
Revises: d5e6f7a8b901
Create Date: 2026-12-31 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7f8a9b0c123"
down_revision: Union[str, None] = "d5e6f7a8b901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NOVAS_COLUNAS = (
    "pmc_17_5", "pmc_19_5", "pmc_20_5", "pmc_21", "pmc_22", "pmc_22_5", "pmc_23",
)


def upgrade() -> None:
    for coluna in NOVAS_COLUNAS:
        op.add_column("medicamentos", sa.Column(coluna, sa.Numeric(12, 2), nullable=True))

    # Tudo o que existe ate aqui veio do seed: nasce marcado como demonstrativo.
    op.add_column(
        "historico_precos",
        sa.Column("demonstrativo", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    # O PMC gravado no historico usou o mapa antigo de UF, que estava errado. Nulo faz a
    # comparacao usar o PMC atual do medicamento. O valor antigo fica guardado para o downgrade.
    op.execute(
        "CREATE TABLE historico_precos_pmc_anterior AS "
        "SELECT id, pmc FROM historico_precos WHERE pmc IS NOT NULL"
    )
    op.execute("UPDATE historico_precos SET pmc = NULL")


def downgrade() -> None:
    op.execute(
        "UPDATE historico_precos h SET pmc = a.pmc "
        "FROM historico_precos_pmc_anterior a WHERE a.id = h.id"
    )
    op.drop_table("historico_precos_pmc_anterior")
    op.drop_column("historico_precos", "demonstrativo")
    for coluna in reversed(NOVAS_COLUNAS):
        op.drop_column("medicamentos", coluna)

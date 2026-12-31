"""
Seed demonstrativo para historico de precos.

Todos os precos e nomes de farmacia abaixo sao FICTICIOS. Nenhum valor foi coletado
em estabelecimento real; os registros sao gravados com ``demonstrativo=True``.

Uso:
python -m app.scripts.seed_historico_precos
python -m app.scripts.seed_historico_precos --recriar   # troca os registros demonstrativos
"""
import argparse
from datetime import UTC, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.cmed.aliquotas import resolver_pmc
from app.db.models import HistoricoPreco, Medicamento
from app.db.session import SessionLocal

OBSERVACAO = "Preco ficticio, gerado para demonstracao."

# (fonte, tipo da fonte, dias atras, fator sobre o PMC)
REGISTROS = (
    ("Farmacia Ficticia A", "farmacia", 15, Decimal("0.85")),
    ("Farmacia Ficticia B", "e-commerce", 8, Decimal("0.98")),
    ("Farmacia Ficticia C", "farmacia", 2, Decimal("1.08")),
)

SEMENTES = (
    ("DIPIRONA", "MG"),
    ("LOSARTANA", "SP"),
    ("ROSUVASTATINA", "MG"),
    ("ATORVASTATINA", "MG"),
    ("METFORMINA", "SP"),
    ("OMEPRAZOL", "MG"),
    ("AMOXICILINA", "PR"),
)


def buscar_medicamento_por_termo(db: Session, termo: str) -> Medicamento | None:
    return (
        db.query(Medicamento)
        .filter(
            or_(
                Medicamento.substancia.ilike(f"%{termo}%"),
                Medicamento.produto.ilike(f"%{termo}%"),
            ),
            Medicamento.restricao_hospitalar.is_not(True),
            Medicamento.pmc_18.is_not(None),
        )
        .order_by(Medicamento.id.asc())
        .first()
    )


def calcular_preco(pmc: Decimal, multiplicador: Decimal) -> Decimal:
    return (pmc * multiplicador).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def popular(db: Session, recriar: bool = False) -> int:
    """Insere os precos ficticios e devolve quantos foram criados. Nao toca nos reais."""
    if recriar:
        db.query(HistoricoPreco).filter(HistoricoPreco.demonstrativo.is_(True)).delete()

    agora = datetime.now(UTC).replace(tzinfo=None)
    inseridos = 0

    for termo, uf in SEMENTES:
        medicamento = buscar_medicamento_por_termo(db, termo)
        if medicamento is None:
            print(f"Nenhum medicamento encontrado para '{termo}'.")
            continue

        pmc = resolver_pmc(medicamento, uf).valor
        if pmc is None:
            print(f"PMC ausente para {medicamento.produto}/{uf}, pulando seed.")
            continue

        ja_existe = (
            db.query(HistoricoPreco)
            .filter(
                HistoricoPreco.medicamento_id == medicamento.id,
                HistoricoPreco.uf == uf,
            )
            .first()
        )
        if ja_existe:
            print(f"Seed ja existe para {medicamento.produto}/{uf}, pulando.")
            continue

        for fonte, tipo_fonte, dias_atras, fator in REGISTROS:
            db.add(
                HistoricoPreco(
                    medicamento_id=medicamento.id,
                    preco=calcular_preco(Decimal(pmc), fator),
                    pmc=pmc,
                    uf=uf,
                    fonte=fonte,
                    tipo_fonte=tipo_fonte,
                    data_coleta=agora - timedelta(days=dias_atras),
                    observacao=OBSERVACAO,
                    demonstrativo=True,
                )
            )
            inseridos += 1

        print(f"Historico demonstrativo: {medicamento.produto} (id={medicamento.id}, uf={uf}).")

    db.commit()
    return inseridos


def main() -> None:
    parser = argparse.ArgumentParser(description="Popula precos ficticios de demonstracao")
    parser.add_argument(
        "--recriar",
        action="store_true",
        help="apaga e recria os registros demonstrativos (nao afeta precos reais)",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        print(f"Seed concluido com {popular(db, args.recriar)} registros inseridos.")


if __name__ == "__main__":
    main()

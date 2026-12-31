import type { RegraPmc } from '../services/api'

const MOTIVOS: Record<RegraPmc['status'], string> = {
  confirmado: '',
  aliquota_nao_confirmada: 'PMC não exibido: a alíquota de ICMS desta UF não foi confirmada.',
  restricao_hospitalar: 'Medicamento de uso hospitalar: não é vendido pelo PMC.',
  nao_publicado: 'A CMED não publicou PMC para esta apresentação.',
}

function formatarData(dataISO: string): string {
  return dataISO.split('-').reverse().join('/')
}

export function RegraPmcInfo({ regra }: { regra: RegraPmc }) {
  return (
    <div className="regra-pmc">
      {regra.status === 'confirmado' ? (
        <p>
          ICMS de {regra.aliquota_icms?.toLocaleString('pt-BR')}%. Reduções e isenções estaduais
          específicas não são consideradas.
        </p>
      ) : (
        <p className="regra-pmc__motivo">{MOTIVOS[regra.status]}</p>
      )}
      <p>
        Fonte:{' '}
        <a href={regra.fonte_url} target="_blank" rel="noreferrer">
          {regra.base_legal}
        </a>{' '}
        (consulta em {formatarData(regra.consultado_em)})
      </p>
    </div>
  )
}

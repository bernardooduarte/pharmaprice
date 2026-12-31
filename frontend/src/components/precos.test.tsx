import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { ComparacaoPrecos, HistoricoPreco, RegraPmc } from '../services/api'
import HistoricoPrecosTable from './HistoricoPrecosTable'
import PmcPricingCard from './PmcPricingCard'

afterEach(cleanup)

const regra: RegraPmc = {
  status: 'confirmado',
  aliquota_icms: 19.5,
  base_legal: 'Lei 11.580/1996',
  fonte_url: 'https://www.sefanet.pr.gov.br/',
  consultado_em: '2026-12-31',
  mensagem: null,
}

function comparacao(extra: Partial<ComparacaoPrecos> = {}, demonstrativo = true): ComparacaoPrecos {
  return {
    medicamento_id: 1,
    produto: 'X',
    substancia: 'X',
    apresentacao: 'X',
    uf: 'PR',
    pmc: 20,
    regra_pmc: regra,
    precos_encontrados: [
      {
        preco: 22,
        fonte: 'Farmacia Ficticia A',
        tipo_fonte: 'farmacia',
        data_coleta: '2026-12-01T00:00:00',
        demonstrativo,
        acima_pmc: true,
        diferenca_valor: 2,
        diferenca_percentual: 10,
      },
    ],
    ...extra,
  }
}

function historico(demonstrativo: boolean): HistoricoPreco[] {
  return [
    {
      id: 1,
      medicamento_id: 1,
      preco: 22,
      pmc: 20,
      uf: 'PR',
      fonte: 'Farmacia Ficticia A',
      tipo_fonte: 'farmacia',
      data_coleta: '2026-12-01T00:00:00',
      observacao: null,
      demonstrativo,
      created_at: '2026-12-01T00:00:00',
    },
  ]
}

describe('preços simulados', () => {
  it('são identificados na comparação com o PMC', () => {
    render(<PmcPricingCard comparacao={comparacao()} />)
    expect(screen.getByRole('note').textContent).toContain('fictícios')
    expect(screen.queryByText('Preços coletados')).toBeNull()
  })

  it('são identificados no histórico', () => {
    render(<HistoricoPrecosTable historico={historico(true)} uf="PR" />)
    expect(screen.getByRole('note')).toBeTruthy()
    expect(screen.queryByText('Data coleta')).toBeNull()
  })

  it('não recebem o aviso quando o preço é real', () => {
    render(<PmcPricingCard comparacao={comparacao({}, false)} />)
    expect(screen.queryByRole('note')).toBeNull()
    expect(screen.getByText('Preços coletados')).toBeTruthy()
  })
})

describe('regra do PMC', () => {
  it('mostra alíquota, fonte e data da consulta', () => {
    const { container } = render(<PmcPricingCard comparacao={comparacao()} />)
    expect(container.textContent).toContain('ICMS de 19,5%')
    expect(container.textContent).toContain('31/12/2026')
    expect(screen.getByRole('link').getAttribute('href')).toBe(regra.fonte_url)
  })

  it('explica por que não há PMC quando a alíquota não foi confirmada', () => {
    render(
      <PmcPricingCard
        comparacao={comparacao({
          pmc: null,
          regra_pmc: { ...regra, status: 'aliquota_nao_confirmada', aliquota_icms: null },
          precos_encontrados: [],
        })}
      />,
    )
    expect(screen.getByText(/não foi confirmada/)).toBeTruthy()
  })
})

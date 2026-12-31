/** Deixa claro que os preços de farmácia são fictícios; só o PMC vem da CMED. */
export function AvisoDemonstrativo() {
  return (
    <p className="aviso-demonstrativo" role="note">
      <strong>Preços simulados.</strong> Farmácias e valores são fictícios, criados para demonstrar a
      comparação. Só o PMC vem da lista oficial da CMED.
    </p>
  )
}

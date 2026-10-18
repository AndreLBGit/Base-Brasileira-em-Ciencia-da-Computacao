import type { ReactNode } from 'react'
import { Plus, X } from 'lucide-react'
import type { BooleanClause, BooleanField, BooleanOp } from '../../types'

export const MAX_CLAUSES = 6

export const EMPTY_CLAUSE: BooleanClause = { op: 'AND', term: '', field: 'all' }

const OPERATORS: BooleanOp[] = ['AND', 'OR', 'NOT']
const FIELDS: { value: BooleanField; label: string }[] = [
  { value: 'all', label: 'Todos os campos' },
  { value: 'title', label: 'Título' },
  { value: 'abstract', label: 'Resumo' },
  { value: 'keywords', label: 'Palavras-chave' },
  { value: 'author', label: 'Autor' },
]

/** Resumo legivel das linhas, ex.: redes AND grafos NOT hardware (historico e destaque dos termos). */
export function clausesToText(clauses: BooleanClause[]): string {
  return clauses
    .filter((c) => c.term.trim())
    .map((c, i) => (i === 0 ? c.term.trim() : `${c.op} ${c.term.trim()}`))
    .join(' ')
}

const selectClass = 'h-12 bg-white text-[15px] text-tinta px-3 cursor-pointer focus:outline-none focus:bg-brand-50'
const inputClass =
  'flex-1 min-w-0 h-12 px-4 text-base sm:text-[15px] bg-white text-brand-700 ' +
  'placeholder:text-[#6b6b6b] focus:outline-none'

interface Props {
  clauses: BooleanClause[]
  onChange: (clauses: BooleanClause[]) => void
  /** Botao de buscar, alinhado a primeira linha */
  submit: ReactNode
  /** Cor do texto de ajuda, conforme o fundo (claro ou azul) */
  hintClassName?: string
}

/**
 * Busca booleana em linhas: a primeira e a busca principal, cada linha extra combina com as
 * anteriores (AND, OR, NOT) e escolhe o campo onde procurar. A combinacao e feita da esquerda
 * para a direita: ((1 AND 2) OR 3) NOT 4.
 */
export default function BooleanBuilder({ clauses, onChange, submit, hintClassName = 'text-tinta/70' }: Props) {
  function patch(index: number, change: Partial<BooleanClause>) {
    onChange(clauses.map((c, i) => (i === index ? { ...c, ...change } : c)))
  }

  return (
    <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-start" role="search">
      <div className="flex-1 min-w-0 flex flex-col gap-3">
        {clauses.map((clause, i) => (
          <div key={i} className="flex items-stretch gap-2">
            {i > 0 && (
              <button
                type="button"
                onClick={() => onChange(clauses.filter((_, j) => j !== i))}
                aria-label={`Remover linha ${i + 1}`}
                title="Remover linha"
                className="w-12 h-12 shrink-0 rounded-[10px] bg-red-600 hover:bg-red-700 text-white inline-flex
                           items-center justify-center transition-colors"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            )}
            <div className="flex flex-1 min-w-0 flex-wrap sm:flex-nowrap rounded-[10px] overflow-hidden border border-linha bg-white divide-x divide-linha focus-within:border-brand-300">
              {i > 0 && (
                <select
                  aria-label={`Operador da linha ${i + 1}`}
                  value={clause.op}
                  onChange={(e) => patch(i, { op: e.target.value as BooleanOp })}
                  className={`${selectClass} w-[88px] font-semibold text-brand-600`}
                >
                  {OPERATORS.map((op) => (
                    <option key={op} value={op}>
                      {op}
                    </option>
                  ))}
                </select>
              )}
              <input
                type="search"
                value={clause.term}
                onChange={(e) => patch(i, { term: e.target.value })}
                aria-label={`Termos da linha ${i + 1}`}
                placeholder="Digite uma ou mais palavras"
                className={inputClass}
              />
              <select
                aria-label={`Campo da linha ${i + 1}`}
                value={clause.field}
                onChange={(e) => patch(i, { field: e.target.value as BooleanField })}
                className={`${selectClass} w-[170px]`}
              >
                {FIELDS.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        ))}

        <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
          <p className={hintClassName}>
            Cada linha casa todas as palavras digitadas. As linhas são combinadas de cima para baixo.
          </p>
          {clauses.length < MAX_CLAUSES && (
            <button
              type="button"
              onClick={() => onChange([...clauses, { ...EMPTY_CLAUSE }])}
              className="inline-flex items-center gap-1.5 h-9 px-3 rounded-[10px] border border-linha bg-white
                         text-sm font-semibold text-brand-600 hover:border-brand-300 transition-colors"
            >
              <Plus className="w-4 h-4" aria-hidden="true" />
              Adicionar outro campo
            </button>
          )}
        </div>
      </div>
      {submit}
    </div>
  )
}

import type { FilterSearchOptions } from '../../types'

/** Cada caixa de "Tipo de publicação" pode cobrir mais de um article_type do banco. */
export const PUBLICATION_TYPES = [
  { label: 'Artigos de revista', values: ['artigo'] },
  { label: 'Anais de eventos', values: ['artigo_conferencia'] },
  { label: 'Livros e capítulos', values: ['capitulo_livro'] },
  { label: 'Teses e dissertações', values: ['tese', 'dissertacao'] },
]

const SEARCH_IN: { value: FilterSearchOptions['search_in']; label: string }[] = [
  { value: 'title', label: 'Título' },
  { value: 'abstract', label: 'Resumo' },
  { value: 'keywords', label: 'Palavras-chave' },
  { value: 'author', label: 'Autor' },
  { value: 'all', label: 'Todos os campos' },
]

const MATCH_MODES: { value: FilterSearchOptions['match_mode']; label: string; hint: string }[] = [
  { value: 'weighted', label: 'Ponderado', hint: 'Ordena por relevância: título pesa mais que resumo' },
  { value: 'any', label: 'Qualquer palavra', hint: 'Basta conter uma das palavras' },
  { value: 'all', label: 'Todas as palavras', hint: 'Deve conter todas as palavras, em qualquer ordem' },
  { value: 'phrase', label: 'Frase exata', hint: 'Procura o texto exatamente como digitado' },
]

const MAX_RESULTS = [100, 500, 1000, 5000]

interface Props {
  options: FilterSearchOptions
  onOptionsChange: (options: FilterSearchOptions) => void
  yearFrom: string
  yearTo: string
  onYearFromChange: (v: string) => void
  onYearToChange: (v: string) => void
  /** article_types marcados (lista de valores); vazio em options = todos */
  types: string[]
  onTypesChange: (types: string[]) => void
  /** coluna estreita (tela inicial): menos colunas */
  compact?: boolean
}

/** Ano tem so 4 digitos: ignora letras, sinais e o que passar disso. */
function onlyYearDigits(value: string): string {
  return value.replace(/\D/g, '').slice(0, 4)
}

const inputClass =
  'h-11 w-full px-3 rounded-[10px] bg-white border border-linha text-[15px] text-tinta focus:border-brand-300 focus:outline-none'
const headingClass = 'font-sans text-sm font-bold text-brand-600 mb-3'
const optionClass = 'flex items-start gap-2.5 text-[14px] leading-snug cursor-pointer'
const controlClass = 'w-4 h-4 mt-0.5 shrink-0 accent-[#16325c]'

export default function FilterSearchPanel({
  options,
  onOptionsChange,
  yearFrom,
  yearTo,
  onYearFromChange,
  onYearToChange,
  types,
  onTypesChange,
  compact = false,
}: Props) {
  function toggleType(values: string[]) {
    const checked = values.every((v) => types.includes(v))
    onTypesChange(checked ? types.filter((t) => !values.includes(t)) : [...new Set([...types, ...values])])
  }

  return (
    <fieldset className="mt-4 bg-white border border-linha rounded-2xl p-5 lg:p-6">
      <legend className="sr-only">Filtros da pesquisa</legend>
      <div className={`grid gap-6 sm:grid-cols-2 ${compact ? '' : 'lg:grid-cols-[170px_1fr_1fr_1.3fr_1fr]'}`}>
        <div className="flex sm:flex-col gap-4">
          <label className="flex flex-col gap-1.5 text-sm font-medium text-brand-600 flex-1">
            Ano inicial
            <input
              type="text"
              inputMode="numeric"
              maxLength={4}
              pattern="\d{4}"
              autoComplete="off"
              value={yearFrom}
              onChange={(e) => onYearFromChange(onlyYearDigits(e.target.value))}
              placeholder="aaaa"
              aria-invalid={yearFrom.length > 0 && yearFrom.length < 4}
              className={inputClass}
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium text-brand-600 flex-1">
            Ano final
            <input
              type="text"
              inputMode="numeric"
              maxLength={4}
              pattern="\d{4}"
              autoComplete="off"
              value={yearTo}
              onChange={(e) => onYearToChange(onlyYearDigits(e.target.value))}
              placeholder="aaaa"
              aria-invalid={yearTo.length > 0 && yearTo.length < 4}
              className={inputClass}
            />
          </label>
        </div>

        <div role="group" aria-labelledby="fs-types">
          <h3 id="fs-types" className={headingClass}>Tipo de publicação</h3>
          <div className="flex flex-col gap-2.5">
            {PUBLICATION_TYPES.map((t) => (
              <label key={t.label} className={optionClass}>
                <input
                  type="checkbox"
                  checked={t.values.every((v) => types.includes(v))}
                  onChange={() => toggleType(t.values)}
                  className={controlClass}
                />
                {t.label}
              </label>
            ))}
          </div>
        </div>

        <div role="radiogroup" aria-labelledby="fs-in">
          <h3 id="fs-in" className={headingClass}>Local de pesquisa</h3>
          <div className="flex flex-col gap-2.5">
            {SEARCH_IN.map((o) => (
              <label key={o.value} className={optionClass}>
                <input
                  type="radio"
                  name="search_in"
                  checked={options.search_in === o.value}
                  onChange={() => onOptionsChange({ ...options, search_in: o.value })}
                  className={controlClass}
                />
                {o.label}
              </label>
            ))}
          </div>
        </div>

        <div role="radiogroup" aria-labelledby="fs-mode">
          <h3 id="fs-mode" className={headingClass}>Método de busca</h3>
          <div className="flex flex-col gap-2.5">
            {MATCH_MODES.map((o) => (
              <label key={o.value} className={optionClass} title={o.hint}>
                <input
                  type="radio"
                  name="match_mode"
                  checked={options.match_mode === o.value}
                  onChange={() => onOptionsChange({ ...options, match_mode: o.value })}
                  className={controlClass}
                />
                <span>
                  {o.label}
                  <span className="block text-xs text-tinta/60">{o.hint}</span>
                </span>
              </label>
            ))}
          </div>
        </div>

        <div role="radiogroup" aria-labelledby="fs-max">
          <h3 id="fs-max" className={headingClass}>Limite de resultados</h3>
          <div className="flex flex-col gap-2.5">
            {MAX_RESULTS.map((n) => (
              <label key={n} className={optionClass}>
                <input
                  type="radio"
                  name="max_results"
                  checked={options.max_results === n}
                  onChange={() => onOptionsChange({ ...options, max_results: n })}
                  className={controlClass}
                />
                {n.toLocaleString('pt-BR')}
              </label>
            ))}
          </div>
        </div>
      </div>
    </fieldset>
  )
}

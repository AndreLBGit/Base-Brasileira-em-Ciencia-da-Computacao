import { DEFAULT_FILTER_OPTIONS, type BooleanClause, type FilterSearchOptions } from '../types'
import { EMPTY_CLAUSE, MAX_CLAUSES } from '../components/search/BooleanBuilder'

export const ALL_TYPE_VALUES = ['artigo', 'artigo_conferencia', 'capitulo_livro', 'tese', 'dissertacao']

export interface FilterDraft {
  options: FilterSearchOptions
  /** article_type marcados */
  types: string[]
  yearFrom: string
  yearTo: string
}

export const DEFAULT_FILTER_DRAFT: FilterDraft = {
  options: DEFAULT_FILTER_OPTIONS,
  types: ALL_TYPE_VALUES,
  yearFrom: '',
  yearTo: '',
}

/** Mantem so anos completos (4 digitos) e troca a ordem se o inicial passar do final. */
export function orderedYears(from: string, to: string): [string, string] {
  const f = /^\d{4}$/.test(from) ? from : ''
  const t = /^\d{4}$/.test(to) ? to : ''
  return f && t && Number(f) > Number(t) ? [t, f] : [f, t]
}

/** Parametros de URL (?mode=filter&in=...) para abrir /artigos ja em "Por filtros". */
export function filterDraftToParams(draft: FilterDraft): Record<string, string> {
  const params: Record<string, string> = {
    mode: 'filter',
    in: draft.options.search_in,
    method: draft.options.match_mode,
    max: String(draft.options.max_results),
  }
  if (draft.types.length > 0 && draft.types.length < ALL_TYPE_VALUES.length) params.types = draft.types.join(',')
  const [from, to] = orderedYears(draft.yearFrom, draft.yearTo)
  if (from) params.from = from
  if (to) params.to = to
  return params
}

/** Le a URL; devolve null quando ela nao pede busca por filtros. Valores invalidos caem no padrao. */
export function filterDraftFromParams(params: URLSearchParams): FilterDraft | null {
  if (params.get('mode') !== 'filter') return null
  const d = DEFAULT_FILTER_OPTIONS
  const pick = <T extends string>(value: string | null, allowed: readonly T[], fallback: T): T =>
    allowed.includes(value as T) ? (value as T) : fallback
  const max = Number(params.get('max'))
  const types = (params.get('types') ?? '').split(',').filter((t) => ALL_TYPE_VALUES.includes(t))
  return {
    options: {
      ...d,
      search_in: pick(params.get('in'), ['title', 'abstract', 'keywords', 'author', 'all'], d.search_in),
      match_mode: pick(params.get('method'), ['any', 'all', 'phrase', 'weighted'], d.match_mode),
      max_results: [100, 500, 1000, 5000].includes(max) ? max : d.max_results,
    },
    types: types.length > 0 ? types : ALL_TYPE_VALUES,
    yearFrom: /^\d{4}$/.test(params.get('from') ?? '') ? params.get('from')! : '',
    yearTo: /^\d{4}$/.test(params.get('to') ?? '') ? params.get('to')! : '',
  }
}

const BOOLEAN_OPS = ['AND', 'OR', 'NOT']
const BOOLEAN_FIELDS = ['all', 'title', 'abstract', 'keywords', 'author']

/** Linhas da busca booleana na URL: ?mode=boolean&clauses=[{op,term,field}]. So linhas com texto vao. */
export function clausesToParams(clauses: BooleanClause[]): Record<string, string> {
  const filled = clauses.filter((c) => c.term.trim())
  return filled.length > 0 ? { mode: 'boolean', clauses: JSON.stringify(filled) } : { mode: 'boolean' }
}

/** Le as linhas da URL, descartando o que nao for valido; sempre devolve ao menos uma linha. */
export function clausesFromParams(params: URLSearchParams): BooleanClause[] {
  let parsed: unknown
  try {
    parsed = JSON.parse(params.get('clauses') ?? '[]')
  } catch {
    parsed = []
  }
  const rows = Array.isArray(parsed) ? parsed : []
  const clauses = rows
    .filter((r): r is Record<string, unknown> => !!r && typeof r === 'object')
    .slice(0, MAX_CLAUSES)
    .map((r) => ({
      op: BOOLEAN_OPS.includes(r.op as string) ? (r.op as BooleanClause['op']) : 'AND',
      term: typeof r.term === 'string' ? r.term.slice(0, 300) : '',
      field: BOOLEAN_FIELDS.includes(r.field as string) ? (r.field as BooleanClause['field']) : 'all',
    }))
  return clauses.length > 0 ? clauses : [{ ...EMPTY_CLAUSE }]
}

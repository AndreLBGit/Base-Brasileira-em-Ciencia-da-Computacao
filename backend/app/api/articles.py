import json
import re
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, extract, cast, Text, and_, or_, not_, case, literal
from app.api.deps import require_admin
from app.core.database import get_db, Article
from app.schemas.schemas import ArticleResponse, SearchRequest, SearchResponse
from app.core.elasticsearch_client import get_elasticsearch_client, article_to_index_dict
from typing import List


def _strip_boolean_operators(query: str) -> str:
    clean = re.sub(r'\b(AND|OR|NOT)\b', ' ', query)
    clean = re.sub(r'[()"]', ' ', clean)
    return ' '.join(clean.split())


SEARCH_FIELDS = {
    "title": lambda: [Article.title],
    "abstract": lambda: [Article.abstract],
    "keywords": lambda: [cast(Article.keywords, Text)],
    "author": lambda: [cast(Article.authors, Text)],
    "all": lambda: [Article.title, Article.abstract, cast(Article.keywords, Text), cast(Article.authors, Text)],
}
# peso de cada campo no metodo "ponderado"
FIELD_WEIGHTS = {"title": 5, "keywords": 3, "abstract": 2, "author": 2}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like_any(column, term: str):
    """
    ILIKE do termo na coluna. Colunas JSON (autores, palavras-chave) guardam acentos escapados
    ("Jo\\u00e3o"), entao o termo tambem e comparado na forma escapada.
    """
    patterns = {term, json.dumps(term)[1:-1]}
    return or_(*[column.ilike(f"%{_escape_like(p)}%", escape="\\") for p in patterns])


def _field_columns(search_in: str):
    return SEARCH_FIELDS.get(search_in, SEARCH_FIELDS["all"])()


def _text_filter(text, search_in="title_abstract", match_mode="phrase"):
    """
    Clausula SQL do texto digitado. `search_in` "title_abstract" e o comportamento da busca padrao;
    match_mode: phrase (texto inteiro), any (qualquer palavra), all (todas as palavras).
    """
    text = (text or "").strip()
    if not text:
        return None
    columns = [Article.title, Article.abstract] if search_in == "title_abstract" else _field_columns(search_in)

    def in_columns(term):
        return or_(*[_like_any(c, term) for c in columns])

    if match_mode == "phrase":
        return in_columns(text)
    terms = [t for t in text.split() if len(t) > 1] or [text]
    parts = [in_columns(t) for t in terms]
    return and_(*parts) if match_mode == "all" else or_(*parts)


def _boolean_filter(clauses):
    """
    Combina as linhas da busca booleana da esquerda para a direita, como o SciELO:
    ((1 AND 2) OR 3) NOT 4. Cada linha casa todas as palavras digitadas, em qualquer ordem,
    no campo escolhido. Linhas sem texto sao ignoradas; o operador da primeira nao conta.
    """
    result = None
    for clause in clauses or []:
        current = _text_filter(clause.term, clause.field, "all")
        if current is None:
            continue
        if result is None:
            result = current
        elif clause.op == "OR":
            result = or_(result, current)
        elif clause.op == "NOT":
            result = and_(result, not_(current))
        else:
            result = and_(result, current)
    return result


def _relevance_score(text, search_in):
    """Soma o peso de cada campo em que cada palavra aparece (metodo ponderado)."""
    terms = [t for t in (text or "").split() if len(t) > 1] or ([text] if text else [])
    fields = ["title", "keywords", "abstract", "author"] if search_in == "all" else [search_in]
    score = literal(0)
    for term in terms:
        for f in fields:
            col = SEARCH_FIELDS[f]()[0]
            score = score + case((_like_any(col, term), FIELD_WEIGHTS[f]), else_=0)
    return score


def _compute_sql_facets(db, base_filters, magazine_id, year_from, year_to, language, keyword=None, has_doi=None):
    """
    Compute facets for all filter dimensions.
    Each dimension excludes its own filter so the user can switch values.
    """

    def base():
        return db.query(Article).filter(*base_filters)

    def apply_year(q):
        if year_from:
            q = q.filter(Article.publication_date >= date(year_from, 1, 1))
        if year_to:
            q = q.filter(Article.publication_date <= date(year_to, 12, 31))
        return q

    def apply_keyword(q):
        if keyword:
            q = q.filter(cast(Article.keywords, Text).ilike(f'%"{keyword}"%'))
        return q

    def apply_doi(q):
        if has_doi is True:
            q = q.filter(Article.doi.isnot(None))
        elif has_doi is False:
            q = q.filter(Article.doi.is_(None))
        return q

    # --- Revista facets (no magazine_id filter) ---
    mag_q = apply_doi(apply_keyword(apply_year(base())))
    if language:
        mag_q = mag_q.filter(Article.language == language)
    by_magazine = [
        {"id": r[0], "count": r[1]}
        for r in mag_q.with_entities(Article.magazine_id, func.count(Article.id))
        .group_by(Article.magazine_id).all()
    ]

    # --- Ano facets (no year filter) ---
    yr_q = apply_doi(apply_keyword(base()))
    if magazine_id:
        yr_q = yr_q.filter(Article.magazine_id == magazine_id)
    if language:
        yr_q = yr_q.filter(Article.language == language)
    yr_q = yr_q.filter(Article.publication_date.isnot(None))
    year_col = extract('year', Article.publication_date)
    by_year = [
        {"year": str(int(r[0])), "count": r[1]}
        for r in yr_q.with_entities(year_col, func.count(Article.id))
        .group_by(year_col).order_by(year_col).all()
        if r[0] is not None
    ]

    # --- Idioma facets (no language filter) ---
    lang_q = apply_doi(apply_keyword(apply_year(base())))
    if magazine_id:
        lang_q = lang_q.filter(Article.magazine_id == magazine_id)
    lang_q = lang_q.filter(Article.language.isnot(None))
    by_language = [
        {"code": r[0], "count": r[1]}
        for r in lang_q.with_entities(Article.language, func.count(Article.id))
        .group_by(Article.language).order_by(desc(func.count(Article.id))).all()
    ]

    # --- DOI facets (no has_doi filter) ---
    doi_q = apply_keyword(apply_year(base()))
    if magazine_id:
        doi_q = doi_q.filter(Article.magazine_id == magazine_id)
    if language:
        doi_q = doi_q.filter(Article.language == language)
    with_doi = doi_q.filter(Article.doi.isnot(None)).count()
    without_doi = doi_q.filter(Article.doi.is_(None)).count()
    by_doi = [
        {"value": "com_doi", "label": "Com DOI", "count": with_doi},
        {"value": "sem_doi", "label": "Sem DOI", "count": without_doi},
    ]

    return {
        "by_magazine": by_magazine,
        "by_year": by_year,
        "by_language": by_language,
        "by_doi": by_doi,
    }


def _compute_keyword_facets(db, base_filters, magazine_id, year_from, year_to, language, has_doi, top_n=15):
    """Aggregate top keywords from matching articles (in Python — no keyword filter applied)."""
    q = db.query(Article.keywords).filter(*base_filters)
    if magazine_id:
        q = q.filter(Article.magazine_id == magazine_id)
    if year_from:
        q = q.filter(Article.publication_date >= date(year_from, 1, 1))
    if year_to:
        q = q.filter(Article.publication_date <= date(year_to, 12, 31))
    if language:
        q = q.filter(Article.language == language)
    if has_doi is True:
        q = q.filter(Article.doi.isnot(None))
    elif has_doi is False:
        q = q.filter(Article.doi.is_(None))

    counts: dict = {}
    for (kws,) in q.all():
        if isinstance(kws, list):
            for kw in kws:
                if kw and isinstance(kw, str):
                    normalized = kw.strip().lower()
                    if normalized:
                        counts[normalized] = counts.get(normalized, 0) + 1

    top = sorted(counts.items(), key=lambda x: x[1], reverse=True)[:top_n]
    return [{"keyword": kw, "count": cnt} for kw, cnt in top]


router = APIRouter(prefix="/articles", tags=["articles"])


@router.get("/", response_model=List[ArticleResponse])
def list_articles(skip: int = 0, limit: int = 20, db: Session = Depends(get_db)):
    articles = db.query(Article).order_by(desc(Article.publication_date)).offset(skip).limit(limit).all()
    return articles


@router.get("/{article_id}", response_model=ArticleResponse)
def get_article(article_id: int, db: Session = Depends(get_db)):
    article = db.query(Article).filter(Article.id == article_id).first()
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artigo não encontrado")
    return article


@router.post("/search", response_model=SearchResponse)
def search_articles(search: SearchRequest, db: Session = Depends(get_db)):
    year_from = search.year_from
    year_to = search.year_to
    if not year_from and search.date_from:
        year_from = search.date_from.year
    if not year_to and search.date_to:
        year_to = search.date_to.year

    # "filter" e a busca por filtros: texto pelo local/metodo escolhidos, tipos e limite de resultados
    is_filter = search.search_type == "filter"
    search_in = search.search_in if is_filter else "title_abstract"
    match_mode = search.match_mode if is_filter else "phrase"
    base_filters = []
    if search.search_type == "boolean" and search.clauses:
        text_clause = _boolean_filter(search.clauses)
    else:
        text_clause = _text_filter(search.query, search_in, match_mode)
    if text_clause is not None:
        base_filters.append(text_clause)
    if is_filter and search.article_types:
        base_filters.append(Article.article_type.in_(search.article_types))

    query = db.query(Article).filter(*base_filters)
    if year_from:
        query = query.filter(Article.publication_date >= date(year_from, 1, 1))
    if year_to:
        query = query.filter(Article.publication_date <= date(year_to, 12, 31))
    if search.magazine_id:
        query = query.filter(Article.magazine_id == search.magazine_id)
    if search.language:
        query = query.filter(Article.language == search.language)
    if search.keyword:
        query = query.filter(cast(Article.keywords, Text).ilike(f'%"{search.keyword}"%'))
    if search.has_doi is True:
        query = query.filter(Article.doi.isnot(None))
    elif search.has_doi is False:
        query = query.filter(Article.doi.is_(None))

    total = query.count()
    page_limit = search.limit
    if is_filter and search.max_results:
        # o limite de resultados corta a lista: a paginacao so enxerga os N primeiros
        total = min(total, search.max_results)
        page_limit = max(0, min(search.limit, search.max_results - search.offset))

    if is_filter and match_mode == "weighted" and search.query.strip():
        score = _relevance_score(search.query, search_in)
        query = query.order_by(desc(score), desc(Article.publication_date))
    else:
        query = query.order_by(desc(Article.publication_date))
    articles = query.offset(search.offset).limit(page_limit).all()

    facets = _compute_sql_facets(
        db, base_filters, search.magazine_id, year_from, year_to,
        search.language, search.keyword, search.has_doi,
    )
    facets["by_keyword"] = _compute_keyword_facets(
        db, base_filters, search.magazine_id, year_from, year_to,
        search.language, search.has_doi,
    )
    facets["search_engine"] = "sql"
    facets["total_results"] = total
    facets["limit"] = search.limit
    facets["offset"] = search.offset

    return SearchResponse(total=total, articles=articles, facets=facets)


@router.post("/elasticsearch/search", response_model=SearchResponse)
def search_elasticsearch(search: SearchRequest, db: Session = Depends(get_db)):
    es_client = get_elasticsearch_client()

    year_from = search.year_from
    year_to = search.year_to
    if not year_from and search.date_from:
        year_from = search.date_from.year
    if not year_to and search.date_to:
        year_to = search.date_to.year

    es_results = es_client.search(
        query=search.query,
        magazine_id=search.magazine_id,
        limit=search.limit,
        offset=search.offset,
        year_from=year_from,
        year_to=year_to,
        language=search.language,
        search_type=search.search_type,
        keyword=search.keyword,
        has_doi=search.has_doi,
    )

    if not es_results.get("available", True):
        clean_text = _strip_boolean_operators(search.query)
        sql_query = db.query(Article)
        fallback_filters = []
        text_clause = _text_filter(clean_text)
        if text_clause is not None:
            fallback_filters.append(text_clause)
            sql_query = sql_query.filter(text_clause)
        if search.magazine_id:
            sql_query = sql_query.filter(Article.magazine_id == search.magazine_id)
        if year_from:
            sql_query = sql_query.filter(Article.publication_date >= date(year_from, 1, 1))
        if year_to:
            sql_query = sql_query.filter(Article.publication_date <= date(year_to, 12, 31))
        if search.language:
            sql_query = sql_query.filter(Article.language == search.language)
        if search.keyword:
            sql_query = sql_query.filter(cast(Article.keywords, Text).ilike(f'%"{search.keyword}"%'))
        if search.has_doi is True:
            sql_query = sql_query.filter(Article.doi.isnot(None))
        elif search.has_doi is False:
            sql_query = sql_query.filter(Article.doi.is_(None))
        total = sql_query.count()
        articles = sql_query.order_by(desc(Article.publication_date)).offset(search.offset).limit(search.limit).all()
        facets = _compute_sql_facets(
            db, fallback_filters, search.magazine_id, year_from, year_to,
            search.language, search.keyword, search.has_doi,
        )
        facets["by_keyword"] = _compute_keyword_facets(
            db, fallback_filters, search.magazine_id, year_from, year_to,
            search.language, search.has_doi,
        )
        facets["search_engine"] = "sql_fallback"
        facets["total_results"] = total
        facets["limit"] = search.limit
        facets["offset"] = search.offset
        return SearchResponse(total=total, articles=articles, facets=facets)

    article_ids = [int(doc.get("article_id")) for doc in es_results.get("articles", [])]
    articles = []
    if article_ids:
        # o IN do SQL nao preserva a ordem: reordena conforme o Elasticsearch devolveu
        by_id = {a.id: a for a in db.query(Article).filter(Article.id.in_(article_ids)).all()}
        articles = [by_id[i] for i in article_ids if i in by_id]

    facets = es_results.get("facets", {})
    facets["search_engine"] = "elasticsearch"
    facets["total_results"] = es_results.get("total", 0)
    facets["limit"] = search.limit
    facets["offset"] = search.offset

    return SearchResponse(total=es_results.get("total", 0), articles=articles, facets=facets)


@router.get("/elasticsearch/suggest")
def suggest_search(q: str, limit: int = 5):
    es_client = get_elasticsearch_client()
    suggestions = es_client.suggest(query=q, limit=limit)
    return {"query": q, "suggestions": suggestions, "count": len(suggestions)}


@router.post("/elasticsearch/reindex", dependencies=[Depends(require_admin)])
def reindex_articles(db: Session = Depends(get_db)):
    try:
        es_client = get_elasticsearch_client()
        es_client.recreate_index()
        articles = db.query(Article).all()
        articles_data = [article_to_index_dict(a) for a in articles]
        es_client.bulk_index_articles(articles_data)
        return {
            "status": "success",
            "message": f"Indexados {len(articles_data)} artigos no Elasticsearch",
            "total_indexed": len(articles_data),
        }
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Erro ao reindexar: {str(e)}")

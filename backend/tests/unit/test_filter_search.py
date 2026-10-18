from datetime import datetime

import pytest

from app.core.database import Article, Magazine


def _article(i, title, abstract="", authors=None, keywords=None, year=2020, article_type="artigo"):
    return Article(
        oai_identifier=f"oai:test:{i}",
        magazine_id=1,
        title=title,
        abstract=abstract,
        authors=authors or [],
        keywords=keywords or [],
        publication_date=datetime(year, 6, 1),
        article_type=article_type,
    )


@pytest.fixture
def articles(db_session):
    # o banco de teste e compartilhado entre testes: parte sempre de uma tabela vazia
    db_session.query(Article).delete()
    db_session.commit()
    db_session.add_all([
        _article(1, "Redes neurais profundas", "Aprendizado com grafos", ["Maria Silva"], ["redes", "ia"], 2018),
        _article(2, "Grafos e algoritmos", "Estudo sobre redes de computadores", ["João Souza"], ["grafos"], 2020),
        _article(3, "Ensino de programação", "Relato de experiência", ["Maria Souza"], ["educação"], 2022, "dissertacao"),
        _article(4, "Anais do simpósio", "Resumo", ["Ana Lima"], ["eventos"], 2024, "artigo_conferencia"),
    ])
    db_session.commit()
    yield
    db_session.query(Article).delete()
    db_session.commit()


def search(client, **body):
    body.setdefault("search_type", "filter")
    resp = client.post("/api/v1/articles/search", json=body)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return data["total"], [a["title"] for a in data["articles"]]


class TestFilterSearch:
    def test_search_in_title_only(self, test_client, articles):
        total, titles = search(test_client, query="redes", search_in="title")
        assert titles == ["Redes neurais profundas"]
        assert total == 1

    def test_search_in_abstract_only(self, test_client, articles):
        _, titles = search(test_client, query="redes", search_in="abstract", match_mode="phrase")
        assert titles == ["Grafos e algoritmos"]

    def test_search_in_keywords(self, test_client, articles):
        _, titles = search(test_client, query="educação", search_in="keywords")
        assert titles == ["Ensino de programação"]

    def test_search_in_author(self, test_client, articles):
        total, _ = search(test_client, query="Souza", search_in="author")
        assert total == 2

    def test_all_fields(self, test_client, articles):
        total, _ = search(test_client, query="redes", search_in="all", match_mode="phrase")
        assert total == 2

    def test_match_any_vs_all(self, test_client, articles):
        any_total, _ = search(test_client, query="redes grafos", search_in="all", match_mode="any")
        all_total, _ = search(test_client, query="redes grafos", search_in="all", match_mode="all")
        assert any_total == 2
        assert all_total == 2
        phrase_total, _ = search(test_client, query="redes grafos", search_in="all", match_mode="phrase")
        assert phrase_total == 0

    def test_weighted_orders_by_field_weight(self, test_client, articles):
        # "redes" esta no titulo do artigo 1 e so no resumo do artigo 2, mesmo sendo o 2 mais novo
        _, titles = search(test_client, query="redes", search_in="all", match_mode="weighted")
        assert titles[0] == "Redes neurais profundas"

    def test_article_types(self, test_client, articles):
        _, titles = search(test_client, article_types=["dissertacao", "artigo_conferencia"])
        assert set(titles) == {"Ensino de programação", "Anais do simpósio"}

    def test_year_range(self, test_client, articles):
        _, titles = search(test_client, year_from=2020, year_to=2022)
        assert set(titles) == {"Grafos e algoritmos", "Ensino de programação"}

    def test_max_results_caps_total_and_pages(self, test_client, articles):
        total, titles = search(test_client, max_results=3, limit=2)
        assert total == 3
        assert len(titles) == 2
        total, titles = search(test_client, max_results=3, limit=2, offset=2)
        assert total == 3
        assert len(titles) == 1
        _, titles = search(test_client, max_results=3, limit=2, offset=4)
        assert titles == []

    def test_wildcards_are_literal(self, test_client, articles):
        total, _ = search(test_client, query="%", search_in="all")
        assert total == 0

    def test_filter_fields_ignored_outside_filter_mode(self, test_client, articles):
        total, _ = search(test_client, search_type="simple", article_types=["tese"], max_results=1)
        assert total == 4

    def test_invalid_search_in_rejected(self, test_client):
        resp = test_client.post("/api/v1/articles/search", json={"search_in": "banana"})
        assert resp.status_code == 422

    def test_absurd_year_rejected_not_500(self, test_client):
        for body in ({"year_from": 33333}, {"year_to": 5}, {"year_from": -1}):
            assert test_client.post("/api/v1/articles/search", json=body).status_code == 422


def boolean(client, clauses, **extra):
    return search(client, search_type="boolean", clauses=clauses, **extra)


class TestBooleanClauses:
    def test_and_across_fields(self, test_client, articles):
        _, titles = boolean(test_client, [
            {"op": "AND", "term": "redes", "field": "title"},
            {"op": "AND", "term": "Maria", "field": "author"},
        ])
        assert titles == ["Redes neurais profundas"]

    def test_or(self, test_client, articles):
        total, _ = boolean(test_client, [
            {"term": "educação", "field": "keywords"},
            {"op": "OR", "term": "eventos", "field": "keywords"},
        ])
        assert total == 2

    def test_not(self, test_client, articles):
        _, titles = boolean(test_client, [
            {"term": "redes", "field": "all"},
            {"op": "NOT", "term": "grafos", "field": "title"},
        ])
        assert titles == ["Redes neurais profundas"]

    def test_left_to_right_precedence(self, test_client, articles):
        # (redes OR educação) AND Souza  ->  so o artigo 2 (redes no resumo) e o 3 (educação) com autor Souza
        total, _ = boolean(test_client, [
            {"term": "redes", "field": "all"},
            {"op": "OR", "term": "educação", "field": "all"},
            {"op": "AND", "term": "Souza", "field": "author"},
        ])
        assert total == 2

    def test_multiple_words_match_in_any_order(self, test_client, articles):
        total, _ = boolean(test_client, [{"term": "profundas redes", "field": "title"}])
        assert total == 1

    def test_blank_rows_ignored_and_first_op_ignored(self, test_client, articles):
        total, _ = boolean(test_client, [
            {"op": "NOT", "term": "redes", "field": "title"},
            {"op": "AND", "term": "   ", "field": "all"},
        ])
        assert total == 1

    def test_all_blank_lists_everything(self, test_client, articles):
        total, _ = boolean(test_client, [{"term": ""}])
        assert total == 4

    def test_combines_with_year_filter(self, test_client, articles):
        _, titles = boolean(test_client, [{"term": "redes", "field": "all"}], year_from=2019)
        assert titles == ["Grafos e algoritmos"]

    def test_too_many_clauses_rejected(self, test_client):
        resp = test_client.post("/api/v1/articles/search", json={
            "search_type": "boolean", "clauses": [{"term": "a"}] * 11})
        assert resp.status_code == 422


class TestMagazineStats:
    def test_stats_cover_issn_editions_open_access_and_keywords(self, test_client, db_session):
        db_session.query(Article).delete()
        magazine = Magazine(name="Revista Teste Filtros", url_oai_pmh="http://x.test/oai-filtros")
        db_session.add(magazine)
        db_session.commit()
        mid = magazine.id
        db_session.add_all([
            Article(oai_identifier="oai:stats:1", magazine_id=mid, title="A", keywords=["Redes", "IA"],
                    publication_date=datetime(2019, 3, 1), issn="1111-2222", volume="1", issue="1", open_access=True),
            Article(oai_identifier="oai:stats:2", magazine_id=mid, title="B", keywords=["redes"],
                    publication_date=datetime(2021, 3, 1), issn="1111-2222", volume="1", issue="2"),
            Article(oai_identifier="oai:stats:3", magazine_id=mid, title="C", keywords=[],
                    publication_date=datetime(2021, 5, 1), issn="1111-2222", volume="1", issue="2"),
        ])
        db_session.commit()
        rows = test_client.get("/api/v1/magazines/stats").json()
        mag = next(r for r in rows if r["magazine_id"] == mid)
        assert mag["articles"] == 3
        assert mag["issn"] == "1111-2222"
        assert mag["issues"] == 2
        assert mag["first_year"] == 2019 and mag["last_year"] == 2021
        assert mag["open_access"] == 1
        assert mag["top_keywords"][0] == {"keyword": "redes", "count": 2}
        db_session.query(Article).delete()
        db_session.delete(magazine)
        db_session.commit()

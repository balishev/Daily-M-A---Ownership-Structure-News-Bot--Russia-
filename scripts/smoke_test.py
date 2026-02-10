import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

# Добавляем корневую директорию проекта в sys.path для импорта ma_bot
sys.path.insert(0, str(Path(__file__).parent.parent))

from ma_bot.config import load_config
from ma_bot.db import Database
from ma_bot.dedupe import dedupe_items, make_id
from ma_bot.digest import build_digest
from ma_bot.logger import setup_logging
from ma_bot.models import NewsItem, ScoredItem
from ma_bot.prefilter import load_keywords, prefilter_items
from ma_bot.time_utils import MSK, get_day_bounds, get_target_date


def _sample_items(target_date: datetime.date) -> list[NewsItem]:
    base_time = datetime.combine(target_date, datetime.min.time()).replace(tzinfo=MSK)
    return [
        NewsItem(
            source="RBC",
            title="ФАС одобрила покупку 51% ООО «РегионАктив» группой «Север»",
            summary="Сделка по покупке контрольного пакета активов в регионах.",
            url="https://example.com/rbc/1",
            published_at=base_time.replace(hour=9),
        ),
        NewsItem(
            source="Kommersant",
            title="Группа «Север» получила одобрение ФАС на покупку доли в ООО «РегионАктив»",
            summary="ФАС разрешила сделку по приобретению 51%.",
            url="https://example.com/kommersant/1",
            published_at=base_time.replace(hour=10),
        ),
        NewsItem(
            source="Interfax",
            title="Компания А объявила дивиденды за 2024 год",
            summary="Совет директоров утвердил дивиденды без изменения контроля.",
            url="https://example.com/interfax/1",
            published_at=base_time.replace(hour=12),
        ),
        NewsItem(
            source="RBC",
            title="Группа Б ведет переговоры о создании совместного предприятия",
            summary="Обсуждается JV с компанией В, активы будут внесены в СП.",
            url="https://example.com/rbc/2",
            published_at=base_time.replace(hour=14),
        ),
        NewsItem(
            source="Kommersant",
            title="Слухи: холдинг может продать актив в регионе",
            summary="Ранние сигналы возможной продажи непрофильного актива.",
            url="https://example.com/kommersant/2",
            published_at=base_time.replace(hour=18),
        ),
    ]


def _mock_parties(item: NewsItem) -> dict:
    title = item.title.lower()
    if "регионактив" in title and "север" in title:
        return {
            "acquirer": ["Группа «Север»"],
            "seller": [],
            "target": ["ООО «РегионАктив»"],
            "acquirer_parent": [],
            "seller_parent": [],
            "target_parent": [],
            "ubo_candidates": [],
        }
    if "совместного предприятия" in title or "jv" in title:
        return {
            "acquirer": ["Группа Б"],
            "seller": [],
            "target": ["СП с компанией В"],
            "acquirer_parent": [],
            "seller_parent": [],
            "target_parent": [],
            "ubo_candidates": [],
        }
    return {
        "acquirer": [],
        "seller": [],
        "target": [],
        "acquirer_parent": [],
        "seller_parent": [],
        "target_parent": [],
        "ubo_candidates": [],
    }


def _mock_score(item: NewsItem) -> int:
    text = f"{item.title} {item.summary}".lower()
    if "одобр" in text or "закры" in text:
        return 90
    if "переговор" in text or "объявил" in text:
        return 75
    if "слух" in text:
        return 55
    return 30


def _mock_event_type(item: NewsItem) -> str:
    text = f"{item.title} {item.summary}".lower()
    if "совместное предприятие" in text or "jv" in text or "сп" in text:
        return "JV"
    if "прод" in text:
        return "asset_sale"
    if "куп" in text or "приобр" in text:
        return "asset_purchase"
    if "реорган" in text:
        return "reorg"
    return "other"


def _mock_status(item: NewsItem) -> str:
    text = f"{item.title} {item.summary}".lower()
    if "одобр" in text:
        return "approved"
    if "закры" in text:
        return "closed"
    if "переговор" in text:
        return "talks"
    if "слух" in text:
        return "rumor"
    return "unknown"


def _to_scored(items: list[NewsItem], min_score: int) -> list[ScoredItem]:
    scored_items: list[ScoredItem] = []
    for item in items:
        score = _mock_score(item)
        parties = _mock_parties(item)
        asset = {
            "name": "",
            "type": "company",
            "sector": "",
            "stake_percent": "51%" if "51" in item.title else "",
            "control_change": "likely" if score >= 70 else "possible",
            "impact_on_group": "Тестовая оценка влияния на периметр группы",
        }
        deal_terms = {
            "price": "",
            "currency": "",
            "valuation": "",
            "structure": "share_deal" if score >= 70 else "unknown",
        }
        scored_items.append(
            ScoredItem(
                id=item.id,
                score=score,
                include=score >= min_score,
                event_type=_mock_event_type(item),
                status=_mock_status(item),
                parties=parties,
                company_type={
                    "target_is_subsidiary": False,
                    "target_is_spv": False,
                    "target_is_regional": "регион" in item.title.lower(),
                    "acquirer_is_subsidiary": False,
                },
                asset=asset,
                deal_terms=deal_terms,
                why_important="Тестовое объяснение влияния на структуру владения.",
                next_questions=["Каков итоговый периметр сделки?"],
                confidence=0.6,
            )
        )
    return scored_items


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test for Daily M&A bot")
    parser.add_argument("--date", help="Target date (YYYY-MM-DD)")
    parser.add_argument("--config", help="Path to config.json", default=None)
    parser.add_argument("--db", help="Override DB path", default="data/ma_bot_smoke.sqlite3")
    args = parser.parse_args()

    config = load_config(args.config)
    setup_logging(config["logging"])

    if args.db:
        config["db"]["path"] = args.db

    db = Database(config["db"]["path"])
    db.init_schema()

    target_date = get_target_date(args.date, tz=MSK)
    start, end = get_day_bounds(target_date, tz=MSK)

    items = _sample_items(target_date)
    existing_titles = db.fetch_raw_titles_in_window(start, end)
    items = dedupe_items(items, existing_titles)

    for item in items:
        item.id = make_id(item.title, item.url, item.published_at)

    inserted = db.insert_raw_news(items)
    print(f"Inserted raw: {inserted}")

    keywords = load_keywords(config["keywords_path"])
    filtered = prefilter_items(items, keywords)
    print(f"Prefilter kept: {len(filtered)} of {len(items)}")

    scored = _to_scored(filtered, min_score=config["digest"]["min_score"])
    inserted_scored = db.insert_scored_news(scored)
    print(f"Inserted scored: {inserted_scored}")

    records = db.fetch_scored_in_window(start, end)
    records = [r for r in records if r.get("score", 0) >= 50]
    digest_messages = build_digest(
        records,
        target_date,
        min_score=config["digest"]["min_score"],
        high_score_threshold=config["digest"]["high_score_threshold"],
        include_early_signals=True,
    )

    print("\n".join(["=" * 80, "DIGEST PREVIEW", "=" * 80]))
    for part in digest_messages:
        print(part)
        print("=" * 80)


if __name__ == "__main__":
    main()

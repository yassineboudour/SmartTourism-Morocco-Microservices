"""FastAPI entry point for catalogue-service."""
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from shared.config import ServiceSettings
from shared.http_hardening import create_service_app

from .repository import CatalogueRepository


class MapPlace(BaseModel):
    place_id: int
    name: str
    category: str
    latitude: float
    longitude: float


class PlaceSummary(MapPlace):
    city: str | None = None
    city_source: str | None = None
    region: str | None = None
    documentary_status: str
    description_excerpt: str | None = None


class Source(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str
    url: str | None = None


class OSMFact(BaseModel):
    key: Literal["fee", "access", "wheelchair", "toilets:wheelchair"]
    value: Literal["yes", "no", "limited", "private", "permissive"]


class OSMObservation(BaseModel):
    facts: list[OSMFact]
    extracted: str
    url: str


class PlaceDetail(PlaceSummary):
    reviewed_context: dict | None = None
    osm_observation: OSMObservation | None = None
    description: str
    description_type: str
    sources: list[Source]
    quality_flags: list[str]
    external_id: str | None = None


class PlacePage(BaseModel):
    items: list[PlaceSummary]
    total: int
    limit: int
    offset: int


class NearbyPlace(PlaceSummary):
    distance_km: float


class CatalogueFilters(BaseModel):
    city_aliases: dict[str, list[str]] = {}
    categories: list[str]
    cities: list[str]


class GovernmentPage(BaseModel):
    items: list[dict]
    total: int
    limit: int
    offset: int


class TravelFilters(BaseModel):
    hotel_provinces: list[str]
    hotel_classifications: list[str]
    agency_cities: list[str]
    guide_cities: list[str]
    guide_categories: list[str]
    statistic_indicators: list[str]


def create_app(settings: ServiceSettings | None = None, repo_factory=CatalogueRepository):
    cfg = settings or ServiceSettings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        repo = await run_in_threadpool(repo_factory, cfg)
        app.state.repo = repo
        await run_in_threadpool(repo.open)
        try:
            yield
        finally:
            await run_in_threadpool(repo.close)

    app = create_service_app(
        service_name="catalogue-service",
        title="SmartTourism Morocco — Catalogue Service",
        settings=cfg,
        lifespan=lifespan,
        rate_limits=(
            ("/api/v1/travel/", 120),
            ("/api/v1/places", 300),
        ),
    )

    router = APIRouter(prefix="/api/v1")

    @router.get("/live", tags=["Health"])
    def api_live():
        return {"service": "catalogue-service", "api": "ok"}

    @router.get("/health", tags=["Health"])
    def health(request: Request):
        return request.app.state.repo.health()

    @router.get("/ready", tags=["Health"])
    def api_ready(request: Request):
        h = request.app.state.repo.health()
        return JSONResponse(h, status_code=200 if h["postgresql"] else 503)

    @app.get("/ready", include_in_schema=False)
    def ready(request: Request):
        h = request.app.state.repo.health()
        return JSONResponse(h, status_code=200 if h["postgresql"] else 503)

    @router.get("/places", response_model=PlacePage, tags=["Catalogue"])
    def places(
        request: Request,
        q: Annotated[str | None, Query(max_length=100)] = None,
        category: Annotated[str | None, Query(max_length=100)] = None,
        city: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ):
        return request.app.state.repo.catalogue(q=q, category=category, city=city, limit=limit, offset=offset)

    @router.get("/places/filters", response_model=CatalogueFilters, tags=["Catalogue"])
    def catalogue_filters(request: Request):
        return request.app.state.repo.catalogue_filters()

    @router.get("/places/nearby", response_model=list[NearbyPlace], tags=["Catalogue"])
    def nearby(
        request: Request,
        latitude: Annotated[float, Query(ge=-90, le=90)],
        longitude: Annotated[float, Query(ge=-180, le=180)],
        radius_km: Annotated[float, Query(gt=0, le=200)] = 5,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ):
        return request.app.state.repo.nearby(latitude, longitude, radius_km, limit)

    @router.get("/places/map", response_model=list[MapPlace], tags=["Catalogue"])
    def map_places(
        request: Request,
        south: Annotated[float, Query(ge=-90, le=90)],
        west: Annotated[float, Query(ge=-180, le=180)],
        north: Annotated[float, Query(ge=-90, le=90)],
        east: Annotated[float, Query(ge=-180, le=180)],
        category: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 80,
    ):
        if not (0 < north - south <= 35 and 0 < east - west <= 40):
            raise HTTPException(422, "Invalid or oversized viewport")
        return request.app.state.repo.map_places(south, west, north, east, category, limit)

    @router.get("/places/{place_id}", response_model=PlaceDetail, tags=["Catalogue"])
    def detail(request: Request, place_id: Annotated[int, Path(gt=0)]):
        row = request.app.state.repo.places.get(place_id)
        if row is None:
            raise HTTPException(404, "Place not found")
        return row

    @router.get("/travel/filters", response_model=TravelFilters, tags=["Travel directories"])
    def travel_filters(request: Request):
        return request.app.state.repo.travel_filters()

    @router.get("/travel/hotels", response_model=GovernmentPage, tags=["Travel directories"])
    def hotels(
        request: Request,
        q: Annotated[str | None, Query(max_length=100)] = None,
        province: Annotated[str | None, Query(max_length=100)] = None,
        classification: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ):
        return request.app.state.repo.government_hotels(q, province, classification, limit, offset)

    @router.get("/travel/hotels/{record_id}", tags=["Travel directories"])
    def hotel(request: Request, record_id: Annotated[int, Path(gt=0)]):
        row = request.app.state.repo.government_record("government_hotels", record_id)
        if row is None:
            raise HTTPException(404, "Historical accommodation record not found")
        return row

    @router.get("/travel/agencies", response_model=GovernmentPage, tags=["Travel directories"])
    def agencies(
        request: Request,
        q: Annotated[str | None, Query(max_length=100)] = None,
        city: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ):
        return request.app.state.repo.government_agencies(q, city, limit, offset)

    @router.get("/travel/agencies/{record_id}", tags=["Travel directories"])
    def agency(request: Request, record_id: Annotated[int, Path(gt=0)]):
        row = request.app.state.repo.government_record("government_travel_agencies", record_id)
        if row is None:
            raise HTTPException(404, "Historical agency record not found")
        return row

    @router.get("/travel/guides", response_model=GovernmentPage, tags=["Travel directories"])
    def guides(
        request: Request,
        q: Annotated[str | None, Query(max_length=100)] = None,
        city: Annotated[str | None, Query(max_length=100)] = None,
        category: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ):
        return request.app.state.repo.government_guides(q, city, category, limit, offset)

    @router.get("/travel/guides/{record_id}", tags=["Travel directories"])
    def guide(request: Request, record_id: Annotated[int, Path(gt=0)]):
        row = request.app.state.repo.government_record("government_tourist_guides", record_id)
        if row is None:
            raise HTTPException(404, "Historical guide record not found")
        return row

    @router.get("/travel/statistics", response_model=GovernmentPage, tags=["Travel directories"])
    def statistics(
        request: Request,
        indicator: Annotated[str | None, Query(max_length=120)] = None,
        dimension: Annotated[str | None, Query(max_length=120)] = None,
        year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ):
        return request.app.state.repo.government_statistics(indicator, dimension, year, limit, offset)

    @router.get("/travel/statistics/{record_id}", tags=["Travel directories"])
    def statistic(request: Request, record_id: Annotated[int, Path(gt=0)]):
        row = request.app.state.repo.government_record("government_tourism_statistics", record_id)
        if row is None:
            raise HTTPException(404, "Historical statistic not found")
        return row

    app.include_router(router)
    return app


app = create_app()

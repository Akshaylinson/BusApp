"""Wire types used by the driver, tracking and fleet clients."""

from datetime import datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

GPSHealth = Literal["LIVE", "DELAYED", "OFFLINE", "UNKNOWN"]


class Assignment(BaseModel):
    service_id: UUID
    vehicle_id: UUID
    label: str
    name: str
    departure: time
    trip_id: UUID | None
    ended_at: datetime | None


class Started(BaseModel):
    trip_id: UUID


class AcceptedLocation(BaseModel):
    interval_seconds: Literal[5, 10, 30]
    sequence: int
    matched: bool | None
    progress_m: float | None


class FleetVehicle(BaseModel):
    id: UUID
    label: str
    public_ref: str | None
    trip_id: UUID | None
    route: str | None
    progress_m: float | None
    recorded_at: datetime | None
    status: GPSHealth | Literal["IDLE"]


class PublicStop(BaseModel):
    id: UUID
    name: str
    name_ml: str
    locality: str


class Occurrence(BaseModel):
    id: UUID
    stop_id: UUID
    name: str
    name_ml: str
    sequence: int
    distance_m: float
    latitude: float
    longitude: float


class LiveOccurrence(Occurrence):
    passed: bool
    eta_seconds: int | None


class PublicService(BaseModel):
    pickup_eta_seconds: int | None = None
    service_id: UUID
    name: str
    direction: str
    departure: time
    operator: str
    label: str
    public_ref: str
    trip_id: UUID | None
    recorded_at: datetime | None
    status: GPSHealth | Literal["SCHEDULED"]


class PublicVehicle(BaseModel):
    public_ref: str
    label: str
    operator: str
    trip_id: UUID | None


class Position(BaseModel):
    latitude: float
    longitude: float


class LiveTrip(BaseModel):
    position: Position | None
    stale: bool
    trip_id: UUID
    label: str
    route: str
    status: GPSHealth
    confidence: Literal["estimated", "unknown"]
    public_ref: str
    version: int
    last_updated_at: datetime | None
    latitude: float | None
    longitude: float | None
    stops: list[LiveOccurrence]
    coordinates: list[tuple[float, float]]

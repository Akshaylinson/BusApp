import csv
import io
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import text

from app.audit.records import record
from app.core.db import one, rows, transaction

from .guardians import school

router = APIRouter(prefix="/school")


class Student(BaseModel):
    reference: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=100)


class Guardian(BaseModel):
    contact: str = Field(min_length=2, max_length=128)
    consent: bool = False
    language: str = Field(default="en", pattern="^(en|ml)$")


class Assignment(BaseModel):
    reference: str
    guardian_id: UUID
    service_id: UUID
    occurrence_id: UUID
    valid_from: date | None = None
    valid_until: date | None = None


class Upload(BaseModel):
    csv_text: str = Field(min_length=1, max_length=500_000)


class Holiday(BaseModel):
    day: date
    reason: str = Field(min_length=1, max_length=160)


@router.get("/students")
async def students(user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db, "SELECT id,reference,display_name FROM students ORDER BY reference"
        )


async def save_student(db, tenant, student):
    return await one(
        db,
        """INSERT INTO students(tenant_id,reference,display_name) VALUES(:t,:reference,:display_name)
        ON CONFLICT(tenant_id,reference) DO UPDATE SET display_name=EXCLUDED.display_name RETURNING id""",
        t=tenant,
        **student.model_dump(),
    )


@router.post("/students")
async def student(body: Student, user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        item = await save_student(db, user.tenant_id, body)
        await record(db, user, "student.saved", item.id)
        return item


def parse_upload(body):
    valid = []
    errors = []
    seen = set()
    try:
        reader = csv.DictReader(
            io.StringIO(body.csv_text.lstrip("\ufeff")), strict=True
        )
        if not reader.fieldnames or set(reader.fieldnames) != {
            "reference",
            "display_name",
        }:
            raise HTTPException(422, "Expected reference,display_name columns")
        for row in reader:
            if len(valid) + len(errors) >= 2000:
                raise HTTPException(413, "Use at most 2000 students per import")
            try:
                item = Student.model_validate(
                    {k: v.strip() for k, v in row.items() if isinstance(v, str)}
                )
                if None in row or item.reference in seen:
                    raise ValueError()
                seen.add(item.reference)
                valid.append(item)
            except (ValidationError, ValueError):
                errors.append(
                    {
                        "row": reader.line_num,
                        "message": "Invalid or duplicate student row",
                    }
                )
    except csv.Error:
        raise HTTPException(422, "Malformed CSV") from None
    return valid, errors


@router.post("/students/import/preview")
async def preview(body: Upload, user=Depends(school)):
    valid, errors = parse_upload(body)
    return {"valid": len(valid), "errors": errors}


@router.post("/students/import/commit")
async def commit(body: Upload, user=Depends(school)):
    valid, errors = parse_upload(body)
    if errors:
        raise HTTPException(422, "Correct all preview errors before import")
    async with transaction(user.tenant_id) as db:
        for item in valid:
            await save_student(db, user.tenant_id, item)
        await record(db, user, "students.imported", user.tenant_id)
    return {"imported": len(valid)}


@router.post("/guardians")
async def guardian(body: Guardian, user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        return await one(
            db,
            """INSERT INTO guardians(tenant_id,contact,consent,language) VALUES(:t,:contact,:consent,:language)
            ON CONFLICT(tenant_id,contact) DO UPDATE SET consent=EXCLUDED.consent,language=EXCLUDED.language RETURNING id,verified,consent""",
            t=user.tenant_id,
            **body.model_dump(),
        )


@router.post("/guardians/{identifier}/verify")
async def verify(identifier: UUID, user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            "UPDATE guardians SET verified=true WHERE id=:id AND consent RETURNING id",
            id=identifier,
        )
        if not item:
            raise HTTPException(409, "Guardian must exist and have consent")
        await record(db, user, "guardian.verified", identifier)
        return item


@router.get("/assignments")
async def assignments(user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            "SELECT id,student_ref,guardian_id,service_id,occurrence_id,valid_from,valid_until FROM school_assignments ORDER BY student_ref",
        )


@router.post("/assignments")
async def assign(body: Assignment, user=Depends(school)):
    if body.valid_from and body.valid_until and body.valid_until < body.valid_from:
        raise HTTPException(422, "Invalid assignment date range")
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            """INSERT INTO school_assignments(tenant_id,guardian_id,student_ref,service_id,route_id,occurrence_id,valid_from,valid_until)
            SELECT s.tenant_id,g.id,st.reference,s.id,s.route_id,rs.id,:valid_from,:valid_until FROM services s JOIN route_stops rs ON rs.route_id=s.route_id,
            students st,guardians g WHERE s.id=:service_id AND rs.id=:occurrence_id AND st.reference=:reference AND g.id=:guardian_id
            ON CONFLICT(guardian_id,student_ref,service_id,occurrence_id) DO UPDATE SET valid_from=EXCLUDED.valid_from,valid_until=EXCLUDED.valid_until RETURNING id""",
            **body.model_dump(),
        )
        if not item:
            raise HTTPException(
                422, "Select a student, guardian and service stop from your school"
            )
        await record(db, user, "assignment.saved", item.id)
        return item


@router.delete("/assignments/{identifier}")
async def unassign(identifier: UUID, user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            "DELETE FROM school_assignments WHERE id=:id RETURNING id",
            id=identifier,
        )
        if not item:
            raise HTTPException(404, "Assignment unavailable")
        await record(db, user, "assignment.removed", identifier)
        return item


@router.get("/calendar")
async def calendar(user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        return await rows(db, "SELECT day,reason FROM school_holidays ORDER BY day")


@router.post("/calendar")
async def holiday(body: Holiday, user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        await db.execute(
            text("""INSERT INTO school_holidays(tenant_id,day,reason) VALUES(:t,:day,:reason)
            ON CONFLICT(tenant_id,day) DO UPDATE SET reason=EXCLUDED.reason"""),
            {"t": user.tenant_id, **body.model_dump()},
        )
        await record(db, user, "holiday.saved", user.tenant_id)
    return body

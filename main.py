import os
import re
import secrets
from datetime import datetime
from typing import List, Optional
from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased
from sqlalchemy import func, true

import models
from database import get_db

load_dotenv()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")

app = FastAPI(title="Coworking Booking API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== PYDANTIC SCHEMAS ====================

class ServiceItem(BaseModel):
    service_id: int
    quantity: int = Field(default=1, ge=1, le=50)

class FullBookingCreate(BaseModel):
    full_name: str
    phone: str
    email: str
    place_id: int
    start_time: datetime
    end_time: datetime
    payment_method: str
    promo_code: Optional[str] = None
    services: List[ServiceItem] = []

class OfficeCreate(BaseModel):
    city_id: int
    title: str
    address: str
    working_hours: str = Field(pattern=r"^\d{2}:\d{2}\s*-\s*\d{2}:\d{2}$")

class WorkplaceCreate(BaseModel):
    office_id: int
    place_number: str
    place_type: str
    price_per_hour: float = Field(gt=0)

class PromoCreate(BaseModel):
    code: str
    discount_percent: int = Field(ge=1, le=90)

# ==================== STATIC FRONTEND ROUTES ====================

@app.get("/")
def serve_frontend():
    return FileResponse("index.html")

@app.get("/app.js")
def serve_js():
    return FileResponse("app.js")

# ==================== CLIENT CATALOG & AVAILABILITY ====================

@app.get("/cities")
def get_cities(db: Session = Depends(get_db)):
    return db.query(models.City).order_by(models.City.city_id).all()

@app.get("/offices")
def get_offices(city_id: int | None = None, db: Session = Depends(get_db)):
    query = db.query(models.Office)
    if city_id:
        query = query.filter(models.Office.city_id == city_id)
    return query.order_by(models.Office.office_id).all()

@app.get("/offices/{office_id}/workplaces")
def get_workplaces(office_id: int, db: Session = Depends(get_db)):
    return (
        db.query(models.Workplace)
        .filter(models.Workplace.office_id == office_id)
        .order_by(models.Workplace.place_number)
        .all()
    )

@app.get("/services")
def get_services(db: Session = Depends(get_db)):
    return db.query(models.Service).order_by(models.Service.service_id).all()

import re

def validate_operating_hours(working_hours: str | None, start_time: datetime, end_time: datetime) -> tuple[bool, str]:
    if not working_hours:
        return True, ""

    # Supports formats like "09:00 - 22:00", "08:00-22:00", "09:00 – 22:00"
    match = re.match(r"^\s*(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})\s*$", working_hours)
    if not match:
        return True, ""

    open_h, open_m, close_h, close_m = map(int, match.groups())
    open_t = datetime.min.time().replace(hour=open_h, minute=open_m)
    close_t = datetime.min.time().replace(hour=close_h, minute=close_m)

    # Disallow overnight multi-day spans and out-of-hours times
    if start_time.date() != end_time.date():
        return False, f"Бронирование возможно только в рамках одного дня ({working_hours})"

    if start_time.time() < open_t or end_time.time() > close_t:
        return False, f"Офис работает с {open_h:02d}:{open_m:02d} до {close_h:02d}:{close_m:02d}"

    return True, ""

@app.get("/workplaces/{place_id}/availability")
def check_availability(
    place_id: int,
    start_time: datetime,
    end_time: datetime,
    db: Session = Depends(get_db)
):
    if end_time <= start_time:
        return {"available": False, "message": "Время окончания должно быть позже начала"}

    workplace = db.query(models.Workplace).filter(models.Workplace.place_id == place_id).first()
    if not workplace:
        return {"available": False, "message": "Рабочее место не найдено"}

    office = db.query(models.Office).filter(models.Office.office_id == workplace.office_id).first()
    if office:
        is_open, hours_msg = validate_operating_hours(office.working_hours, start_time, end_time)
        if not is_open:
            return {"available": False, "message": hours_msg}

    conflict = (
        db.query(models.Booking)
        .filter(
            models.Booking.place_id == place_id,
            models.Booking.status != "cancelled",
            models.Booking.start_time < end_time,
            models.Booking.end_time > start_time,
        )
        .first()
    )
    if conflict:
        return {
            "available": False,
            "message": f"Занято с {conflict.start_time.strftime('%d.%m %H:%M')} до {conflict.end_time.strftime('%H:%M')}"
        }
    return {"available": True, "message": "Место свободно на выбранное время"}

@app.get("/validate-promo")
def validate_promo(code: str, db: Session = Depends(get_db)):
    clean_code = code.strip().upper()
    promo = (
        db.query(models.PromoCode)
        .filter(models.PromoCode.code == clean_code, models.PromoCode.is_active == True)
        .first()
    )
    if promo:
        return {
            "valid": True,
            "discount": promo.discount_percent / 100.0,
            "message": f"Промокод применён: скидка {promo.discount_percent}%"
        }
    return {"valid": False, "discount": 0, "message": "Промокод не найден или неактивен"}

# ==================== BOOKING & PAYMENT ====================

@app.post("/book-and-pay")
def book_and_pay(data: FullBookingCreate, db: Session = Depends(get_db)):
    if data.end_time <= data.start_time:
        raise HTTPException(status_code=400, detail="Время окончания должно быть позже времени начала.")

    # 1. Find or create client (uses UNIQUE index on client.email)
    client = db.query(models.Client).filter(models.Client.email == data.email).first()
    if not client:
        client = models.Client(full_name=data.full_name, phone=data.phone, email=data.email)
        db.add(client)
        db.flush()

   # 2. Calculate workplace price
    workplace = db.query(models.Workplace).filter(models.Workplace.place_id == data.place_id).first()
    if not workplace:
        raise HTTPException(status_code=404, detail="Рабочее место не найдено.")

    # --> PASTE THE OPERATING HOURS CHECK HERE <--
    office = db.query(models.Office).filter(models.Office.office_id == workplace.office_id).first()
    if office:
        is_open, hours_msg = validate_operating_hours(office.working_hours, data.start_time, data.end_time)
        if not is_open:
            raise HTTPException(status_code=400, detail=hours_msg)

    hours = (data.end_time - data.start_time).total_seconds() / 3600
    total_amount = float(workplace.price_per_hour) * hours

    # 3. Check promo code in PostgreSQL (promo_code table)
    promo_obj = None
    discount_applied = 0
    if data.promo_code and data.promo_code.strip():
        clean_code = data.promo_code.strip().upper()
        promo_obj = (
            db.query(models.PromoCode)
            .filter(models.PromoCode.code == clean_code, models.PromoCode.is_active == True)
            .first()
        )
        if not promo_obj:
            raise HTTPException(status_code=400, detail="Указанный промокод недействителен или отключён.")

    # 4. Create booking (triggers PostgreSQL GiST exclusion constraint)
    booking = models.Booking(
        client_id=client.client_id,
        place_id=data.place_id,
        promo_id=promo_obj.promo_id if promo_obj else None,
        start_time=data.start_time,
        end_time=data.end_time,
        status="confirmed"
    )
    db.add(booking)

    try:
        db.flush()

        # 5. Attach extra services with quantity
        for item in data.services:
            srv = db.query(models.Service).filter(models.Service.service_id == item.service_id).first()
            if srv and item.quantity > 0:
                total_amount += float(srv.price) * item.quantity
                db.add(models.BookingService(
                    booking_id=booking.booking_id,
                    service_id=srv.service_id,
                    quantity=item.quantity
                ))

        # 6. Apply discount if promo_id was attached
        if promo_obj:
            discount_applied = promo_obj.discount_percent
            total_amount = total_amount * (1 - promo_obj.discount_percent / 100.0)

        # 7. Record 1:1 payment
        payment = models.Payment(
            booking_id=booking.booking_id,
            amount=round(total_amount, 2),
            payment_date=datetime.now(),
            payment_method=data.payment_method
        )
        db.add(payment)
        db.commit()

        return {
            "message": "Бронирование и оплата успешно оформлены!",
            "booking_id": booking.booking_id,
            "total_paid": round(total_amount, 2),
            "discount_applied": discount_applied
        }
    except IntegrityError as e:
        db.rollback()
        if "no_overlapping_bookings" in str(e.orig):
            raise HTTPException(status_code=409, detail="Это место уже занято на выбранное время!")
        raise HTTPException(status_code=400, detail="Ошибка при сохранении бронирования.")

@app.get("/my-bookings")
def get_my_bookings(email: str, db: Session = Depends(get_db)):
    client = db.query(models.Client).filter(models.Client.email == email).first()
    if not client:
        return []

    results = (
        db.query(models.Booking, models.Workplace, models.Office, models.Payment)
        .join(models.Workplace, models.Booking.place_id == models.Workplace.place_id)
        .join(models.Office, models.Workplace.office_id == models.Office.office_id)
        .outerjoin(models.Payment, models.Booking.booking_id == models.Payment.booking_id)
        .filter(models.Booking.client_id == client.client_id)
        .order_by(models.Booking.start_time.desc())
        .all()
    )

    return [
        {
            "booking_id": b.booking_id,
            "office": o.title,
            "place": f"{w.place_number} ({w.place_type})",
            "start_time": b.start_time.strftime("%d.%m.%Y %H:%M"),
            "end_time": b.end_time.strftime("%H:%M"),
            "status": b.status,
            "amount": float(p.amount) if p else 0
        }
        for b, w, o, p in results
    ]

@app.patch("/bookings/{booking_id}/cancel")
def cancel_booking(booking_id: int, db: Session = Depends(get_db)):
    booking = db.query(models.Booking).filter(models.Booking.booking_id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Бронь не найдена")
    booking.status = "cancelled"
    db.commit()
    return {"message": "Бронь отменена, место снова свободно!"}

# ==================== ADMIN ENDPOINTS ====================

class AdminLogin(BaseModel):
    password: str

def verify_admin(x_admin_password: str = Header(default="")):
    if not secrets.compare_digest(x_admin_password, ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="Неверный пароль администратора")
    return True

@app.post("/admin/login")
def admin_login(data: AdminLogin):
    if not secrets.compare_digest(data.password, ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="Неверный пароль администратора")
    return {"authenticated": True}

@app.post("/admin/offices")
def create_office(data: OfficeCreate, db: Session = Depends(get_db)):
    office = models.Office(**data.model_dump())
    db.add(office)
    db.commit()
    db.refresh(office)
    return {"message": f"Офис '{office.title}' добавлен!", "office_id": office.office_id}

@app.post("/admin/workplaces")
def create_workplace(data: WorkplaceCreate, db: Session = Depends(get_db)):
    place = models.Workplace(**data.model_dump())
    db.add(place)
    db.commit()
    db.refresh(place)
    return {"message": f"Место '{place.place_number}' добавлено!", "place_id": place.place_id}

@app.get("/admin/promos")
def get_promos(db: Session = Depends(get_db)):
    return db.query(models.PromoCode).order_by(models.PromoCode.promo_id).all()

@app.post("/admin/promos")
def create_promo(data: PromoCreate, db: Session = Depends(get_db)):
    promo = models.PromoCode(
        code=data.code.strip().upper(),
                discount_percent=data.discount_percent,
        is_active=True
    )
    db.add(promo)
    try:
        db.commit()
        db.refresh(promo)
        return {"message": f"Промокод {promo.code} ({promo.discount_percent}%) создан!"}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Такой промокод уже существует")

@app.patch("/admin/promos/{promo_id}/toggle")
def toggle_promo(promo_id: int, db: Session = Depends(get_db)):
    promo = db.query(models.PromoCode).filter(models.PromoCode.promo_id == promo_id).first()
    if not promo:
        raise HTTPException(status_code=404, detail="Промокод не найден")
    promo.is_active = not promo.is_active
    db.commit()
    return {"message": f"Статус промокода {promo.code} обновлён"}

@app.get("/admin/bookings")
def get_all_bookings(status: Optional[str] = None, db: Session = Depends(get_db)):
    query = (
        db.query(models.Booking, models.Client, models.Workplace, models.Office, models.Payment)
        .join(models.Client, models.Booking.client_id == models.Client.client_id)
        .join(models.Workplace, models.Booking.place_id == models.Workplace.place_id)
        .join(models.Office, models.Workplace.office_id == models.Office.office_id)
        .outerjoin(models.Payment, models.Booking.booking_id == models.Payment.booking_id)
    )
    if status and status != "all":
        query = query.filter(models.Booking.status == status)

    rows = query.order_by(models.Booking.booking_id.desc()).all()
    return [
        {
            "booking_id": b.booking_id,
            "client_name": c.full_name,
            "client_email": c.email,
            "office": o.title,
            "place": f"{w.place_number} ({w.place_type})",
            "time_range": f"{b.start_time.strftime('%d.%m.%Y %H:%M')} – {b.end_time.strftime('%H:%M')}",
            "status": b.status,
            "amount": float(p.amount) if p else 0,
            "payment_method": p.payment_method if p else "-"
        }
        for b, c, w, o, p in rows
    ]

@app.get("/admin/reports", dependencies=[Depends(verify_admin)])
def get_admin_reports(db: Session = Depends(get_db)):
    office_stats = (
        db.query(
            models.Office.title,
            models.City.name.label("city"),
            func.count(models.Booking.booking_id).label("total_bookings"),
            func.coalesce(func.sum(models.Payment.amount), 0).label("total_revenue")
        )
        .join(models.City, models.Office.city_id == models.City.city_id)
        .outerjoin(models.Workplace, models.Office.office_id == models.Workplace.office_id)
        .outerjoin(
            models.Booking,
            (models.Workplace.place_id == models.Booking.place_id) & (models.Booking.status != "cancelled")
        )
        .outerjoin(models.Payment, models.Booking.booking_id == models.Payment.booking_id)
        .group_by(models.Office.office_id, models.Office.title, models.City.name)
        .order_by(func.coalesce(func.sum(models.Payment.amount), 0).desc())
        .all()
    )

    service_stats = (
        db.query(
            models.Service.title,
            func.coalesce(func.sum(models.BookingService.quantity), 0).label("total_orders"),
            func.coalesce(func.sum(models.BookingService.quantity * models.Service.price), 0).label("total_revenue")
        )
        .outerjoin(models.BookingService, models.Service.service_id == models.BookingService.service_id)
        .outerjoin(
            models.Booking,
            (models.BookingService.booking_id == models.Booking.booking_id) & (models.Booking.status != "cancelled")
        )
        .group_by(models.Service.service_id, models.Service.title)
        .order_by(func.coalesce(func.sum(models.BookingService.quantity), 0).desc())
        .all()
    )

    return {
        "offices": [
            {
                "title": r.title,
                "city": r.city,
                "bookings": r.total_bookings,
                "revenue": float(r.total_revenue)
            }
            for r in office_stats
        ],
        "services": [
            {
                "title": r.title,
                "orders": int(r.total_orders),
                "revenue": float(r.total_revenue)
            }
            for r in service_stats
        ]
    }

@app.get("/admin/above-average-bookings", dependencies=[Depends(verify_admin)])
def get_above_average_bookings(city_id: Optional[int] = None, db: Session = Depends(get_db)):
    # 1. Вложенный подзапрос (scalar subquery): вычисляет средний чек по всем активным броням
    avg_subquery = (
        db.query(func.coalesce(func.avg(models.Payment.amount), 0))
        .join(models.Booking, models.Payment.booking_id == models.Booking.booking_id)
        .filter(models.Booking.status != "cancelled")
        .scalar_subquery()
    )

    # 2. Внешний запрос: отбирает брони, где сумма оплаты строго выше результата подзапроса
    query = (
        db.query(
            models.Booking,
            models.Client,
            models.Workplace,
            models.Office,
            models.City,
            models.Payment,
            avg_subquery.label("avg_check")
        )
        .join(models.Client, models.Booking.client_id == models.Client.client_id)
        .join(models.Workplace, models.Booking.place_id == models.Workplace.place_id)
        .join(models.Office, models.Workplace.office_id == models.Office.office_id)
        .join(models.City, models.Office.city_id == models.City.city_id)
        .join(models.Payment, models.Booking.booking_id == models.Payment.booking_id)
        .filter(
            models.Booking.status != "cancelled",
            models.Payment.amount > avg_subquery
        )
    )

    # Передача фильтра от пользователя (параметризованный запрос)
    if city_id:
        query = query.filter(models.City.city_id == city_id)

    rows = query.order_by(models.Payment.amount.desc()).all()

    return [
        {
            "booking_id": b.booking_id,
            "client_name": c.full_name,
            "city": city.name,
            "office": o.title,
            "place": f"{w.place_number} ({w.place_type})",
            "amount": float(p.amount),
            "avg_check": round(float(avg_val), 2)
        }
        for b, c, w, o, city, p, avg_val in rows
    ]

# Add at the bottom of main.py:
@app.get("/admin/repeat-bookings", dependencies=[Depends(verify_admin)])
def get_repeat_bookings(db: Session = Depends(get_db)):
    b1 = aliased(models.Booking)
    b2 = aliased(models.Booking)

    rows = (
        db.query(
            models.Client.full_name,
            b1.booking_id.label("first_id"),
            b1.start_time.label("first_start"),
            b2.booking_id.label("second_id"),
            b2.start_time.label("second_start"),
        )
        .join(b2, (b1.client_id == b2.client_id) & (b1.booking_id < b2.booking_id))
        .join(models.Client, b1.client_id == models.Client.client_id)
        .filter(b1.status != "cancelled", b2.status != "cancelled")
        .all()
    )

    return [
        {
            "client_name": r.full_name,
            "first_booking": f"#{r.first_id} ({r.first_start.strftime('%d.%m.%Y %H:%M')})",
            "repeat_booking": f"#{r.second_id} ({r.second_start.strftime('%d.%m.%Y %H:%M')})",
        }
        for r in rows
    ]


@app.get("/admin/combo-packages", dependencies=[Depends(verify_admin)])
def get_combo_packages(db: Session = Depends(get_db)):
    # CROSS JOIN: every workplace paired with every extra service
    rows = (
        db.query(
            models.Workplace.place_number,
            models.Workplace.place_type,
            models.Service.title,
            (models.Workplace.price_per_hour + models.Service.price).label("combo_price"),
        )
        .select_from(models.Workplace)
        .join(models.Service, true())
        .order_by(models.Workplace.place_id, models.Service.service_id)
        .all()
    )

    return [
        {
            "place": f"{r.place_number} ({r.place_type})",
            "service": r.title,
            "combo_price": float(r.combo_price),
        }
        for r in rows
    ]
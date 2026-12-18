from sqlalchemy import (
    Column, Integer, String, Numeric, TIMESTAMP, Boolean, ForeignKey,
    CheckConstraint, UniqueConstraint, Index, text
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import relationship
from database import Base


class City(Base):
    __tablename__ = "city"
    city_id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)


class Office(Base):
    __tablename__ = "office"
    office_id = Column(Integer, primary_key=True, index=True)
    city_id = Column(Integer, ForeignKey("city.city_id", ondelete="RESTRICT"), nullable=False, index=True)
    title = Column(String(100), nullable=False)
    address = Column(String(255), nullable=False)
    working_hours = Column(String(100), nullable=False)


class Workplace(Base):
    __tablename__ = "workplace"
    place_id = Column(Integer, primary_key=True, index=True)
    office_id = Column(Integer, ForeignKey("office.office_id", ondelete="CASCADE"), nullable=False, index=True)
    place_number = Column(String(20), nullable=False)
    place_type = Column(String(50), nullable=False)
    price_per_hour = Column(Numeric(10, 2), nullable=False)

    __table_args__ = (
        UniqueConstraint("office_id", "place_number", name="uq_office_place_number"),
    )


class Client(Base):
    __tablename__ = "client"
    client_id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(150), nullable=False)
    phone = Column(String(30), nullable=False)
    email = Column(String(100), unique=True, nullable=False, index=True)


class PromoCode(Base):
    __tablename__ = "promo_code"
    promo_id = Column(Integer, primary_key=True, index=True)
    code = Column(String(30), unique=True, nullable=False, index=True)
    discount_percent = Column(Integer, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        CheckConstraint("discount_percent BETWEEN 1 AND 90", name="chk_promo_discount_range"),
    )


class Booking(Base):
    __tablename__ = "booking"
    booking_id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("client.client_id", ondelete="CASCADE"), nullable=False, index=True)
    place_id = Column(Integer, ForeignKey("workplace.place_id", ondelete="CASCADE"), nullable=False, index=True)
    promo_id = Column(Integer, ForeignKey("promo_code.promo_id", ondelete="SET NULL"), nullable=True, index=True)
    start_time = Column(TIMESTAMP, nullable=False)
    end_time = Column(TIMESTAMP, nullable=False)
    status = Column(String(30), default="confirmed", nullable=False)

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="chk_booking_time_order"),
        ExcludeConstraint(
            ("place_id", "="),
            (text("tsrange(start_time, end_time)"), "&&"),
            name="no_overlapping_bookings",
            using="gist",
            where=text("status != 'cancelled'"),
        ),
        Index(
            "idx_booking_place_time",
            "place_id", "start_time", "end_time",
            postgresql_where=text("status != 'cancelled'")
        ),
    )


class Service(Base):
    __tablename__ = "service"
    service_id = Column(Integer, primary_key=True, index=True)
    title = Column(String(100), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)


class BookingService(Base):
    __tablename__ = "booking_service"
    booking_id = Column(Integer, ForeignKey("booking.booking_id", ondelete="CASCADE"), primary_key=True)
    service_id = Column(Integer, ForeignKey("service.service_id", ondelete="RESTRICT"), primary_key=True)
    quantity = Column(Integer, default=1, nullable=False)


class Payment(Base):
    __tablename__ = "payment"
    payment_id = Column(Integer, primary_key=True, index=True)
    booking_id = Column(Integer, ForeignKey("booking.booking_id", ondelete="CASCADE"), unique=True, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    payment_date = Column(TIMESTAMP, nullable=False, index=True)
    payment_method = Column(String(50), nullable=False)
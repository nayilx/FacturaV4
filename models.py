from sqlalchemy import Column, Integer, String, Float, DateTime, Text, ForeignKey, Boolean
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from database import Base

class DocType(str, enum.Enum):
    RC = "Registro Civil"
    TI = "Tarjeta de Identidad"
    CC = "Cédula de Ciudadanía"
    CE = "Cédula de Extranjería"
    OTRO = "Otro"

class Student(Base):
    __tablename__ = "students"
    id = Column(Integer, primary_key=True, index=True)
    doc_type = Column(String)
    doc_number = Column(String, unique=True, index=True)
    full_name = Column(String, index=True)
    contact_email = Column(String)
    guardian_name = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.now)

class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(String, unique=True, index=True)
    student_name = Column(String, index=True)
    guardian_name = Column(String)
    client_email = Column(String)
    month = Column(String)
    amount = Column(Float)
    payment_method = Column(String)
    observation = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    pdf_path = Column(String)
    
    # Borrado lógico
    is_deleted = Column(Boolean, default=False, index=True)
    deleted_at = Column(DateTime, nullable=True)

    extra_payment = relationship("ExtraPayment", back_populates="payment", uselist=False)
    product_sale = relationship("ProductSale", back_populates="payment", uselist=False)

class ExtraPayment(Base):
    __tablename__ = "extra_payments"
    id = Column(Integer, primary_key=True, index=True)
    payment_invoice_id = Column(String, ForeignKey("payments.invoice_id"))
    event_type = Column(String)
    event_name = Column(String)
    payment = relationship("Payment", back_populates="extra_payment")

class ProductSale(Base):
    __tablename__ = "product_sales"
    id = Column(Integer, primary_key=True, index=True)
    payment_invoice_id = Column(String, ForeignKey("payments.invoice_id"))
    product_type = Column(String)
    quantity = Column(Integer)
    payment = relationship("Payment", back_populates="product_sale")
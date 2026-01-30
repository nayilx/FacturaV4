import os
import uuid
import logging
import stat
from datetime import datetime
from pathlib import Path
from typing import Optional
from io import BytesIO

from fastapi import FastAPI, Depends, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from weasyprint import HTML
from jinja2 import Environment, FileSystemLoader
import aiosmtplib
from email.message import EmailMessage
import openpyxl
from openpyxl.styles import Font, PatternFill

from database import get_db, engine
import models
from pydantic import BaseModel, EmailStr

# Configuración
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TorosAPI")

models.Base.metadata.create_all(bind=engine)

BASE_DIR = Path(__file__).resolve().parent
PDF_DIR = BASE_DIR / "pdfs"
PDF_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Sistema Toros PRO")

# SOLO exponer la carpeta de assets (imágenes), no todo el directorio
assets_path = BASE_DIR / "assets"
assets_path.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory="assets"), name="static")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- SCHEMAS ---
class PaymentCreate(BaseModel):
    student_name: str
    guardian_name: str
    client_email: EmailStr
    month: str
    amount: float
    payment_method: str
    observation: Optional[str] = None # Ya estaba aquí, se mantiene
    doc_type: Optional[str] = None
    doc_number: Optional[str] = None

class EventPaymentCreate(PaymentCreate):
    event_type: str
    event_name: str

class ProductSaleCreate(PaymentCreate):
    product_type: str
    quantity: int

# --- CORE FUNCTIONS ---
async def send_email_with_pdf(recipient: str, subject: str, body: str, pdf_path: Path):
    sender = os.getenv("SENDER_EMAIL")
    password = os.getenv("SENDER_PASSWORD")
    if not sender or not password: return
    
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)
    
    try:
        with open(pdf_path, "rb") as f:
            msg.add_attachment(f.read(), maintype="application", subtype="pdf", filename=pdf_path.name)
        
        await aiosmtplib.send(
            msg, 
            hostname=os.getenv("SMTP_HOST", "smtp.gmail.com"), 
            port=int(os.getenv("SMTP_PORT", 587)), 
            username=sender, 
            password=password, 
            start_tls=True
        )
    except Exception as e:
        logger.error(f"Error email: {e}")

async def generate_invoice_core(data: PaymentCreate, db: Session, bg_tasks: BackgroundTasks, prefix="TR"):
    year = datetime.now().year
    suffix = str(uuid.uuid4())[:4].upper()
    invoice_id = f"{prefix}{year}{suffix}"
    pdf_filename = f"factura_{invoice_id}.pdf"
    pdf_path = PDF_DIR / pdf_filename

    try:
        env = Environment(loader=FileSystemLoader("."))
        template = env.get_template("invoice_template.html")
        
        # Renderizamos con la observación que viene en 'data'
        html = template.render(
            invoice_id=invoice_id, 
            date=datetime.now().strftime("%d/%m/%Y"), 
            **data.dict(), 
            formatted_amount=f"${data.amount:,.0f}"
        )
        
        HTML(string=html, base_url=str(BASE_DIR)).write_pdf(str(pdf_path))
        
        # Proteger PDF contra edición (solo lectura)
        os.chmod(str(pdf_path), stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        
    except Exception as e:
        logger.error(f"Error PDF: {e}")
        raise HTTPException(500, "Error generando PDF")

    new_payment = models.Payment(
        invoice_id=invoice_id,
        student_name=data.student_name,
        guardian_name=data.guardian_name,
        client_email=data.client_email,
        month=data.month,
        amount=data.amount,
        payment_method=data.payment_method,
        observation=data.observation, # Se guarda en la BD
        pdf_path=str(pdf_path),
        is_deleted=False
    )
    db.add(new_payment)
    
    bg_tasks.add_task(send_email_with_pdf, data.client_email, f"Factura Club Toros {invoice_id}", "Adjunto encontrará su comprobante de pago.", pdf_path)
    
    return new_payment, pdf_filename

async def check_or_create_student(data: PaymentCreate, db: Session):
    if not data.doc_number: return
    student = db.query(models.Student).filter(models.Student.doc_number == data.doc_number).first()
    if not student:
        new_student = models.Student(
            doc_type=data.doc_type, doc_number=data.doc_number,
            full_name=data.student_name, contact_email=data.client_email,
            guardian_name=data.guardian_name
        )
        db.add(new_student)
    else:
        student.full_name = data.student_name
        student.contact_email = data.client_email
        student.guardian_name = data.guardian_name
    db.flush()

# --- ENDPOINTS ---

@app.get("/")
async def serve_ui(): return FileResponse('client.html')

@app.get("/api/dashboard")
async def get_dashboard(db: Session = Depends(get_db)):
    query = db.query(models.Payment).filter(models.Payment.is_deleted == False)
    return {"count": query.count(), "amount": query.with_entities(func.sum(models.Payment.amount)).scalar() or 0}

@app.get("/api/students/search/{doc_number}")
async def search_student(doc_number: str, db: Session = Depends(get_db)):
    student = db.query(models.Student).filter(models.Student.doc_number == doc_number).first()
    if not student: return {"found": False}
    return {
        "found": True, "student_name": student.full_name,
        "client_email": student.contact_email, "guardian_name": student.guardian_name,
        "doc_type": student.doc_type
    }

# --- ENDPOINTS DE PAGOS ---

@app.post("/payments")
async def create_payment(data: PaymentCreate, bg: BackgroundTasks, db: Session = Depends(get_db)):
    await check_or_create_student(data, db)
    try:
        p, filename = await generate_invoice_core(data, db, bg, "F")
        db.commit()
        return {"download_url": f"/download/{filename}"}
    except Exception as e: db.rollback(); raise HTTPException(500, str(e))

@app.post("/payments/extra")
async def create_extra(data: EventPaymentCreate, bg: BackgroundTasks, db: Session = Depends(get_db)):
    await check_or_create_student(data, db)
    # Concatenar la info automática con la observación del usuario
    user_obs = data.observation or ""
    data.observation = f"EVENTO: {data.event_type} - {data.event_name}. {user_obs}"
    try:
        p, filename = await generate_invoice_core(data, db, bg, "EV")
        extra = models.ExtraPayment(payment_invoice_id=p.invoice_id, event_type=data.event_type, event_name=data.event_name)
        db.add(extra)
        db.commit()
        return {"download_url": f"/download/{filename}"}
    except Exception as e: db.rollback(); raise HTTPException(500, str(e))

@app.post("/payments/product")
async def create_product(data: ProductSaleCreate, bg: BackgroundTasks, db: Session = Depends(get_db)):
    await check_or_create_student(data, db)
    # Concatenar la info automática con la observación del usuario
    user_obs = data.observation or ""
    data.observation = f"PRODUCTO: {data.quantity} x {data.product_type}. {user_obs}"
    try:
        p, filename = await generate_invoice_core(data, db, bg, "PR")
        prod = models.ProductSale(payment_invoice_id=p.invoice_id, product_type=data.product_type, quantity=data.quantity)
        db.add(prod)
        db.commit()
        return {"download_url": f"/download/{filename}"}
    except Exception as e: db.rollback(); raise HTTPException(500, str(e))

@app.delete("/api/payments/{invoice_id}")
async def delete_payment(invoice_id: str, db: Session = Depends(get_db)):
    payment = db.query(models.Payment).filter(models.Payment.invoice_id == invoice_id).first()
    if not payment: raise HTTPException(404, "No encontrado")
    payment.is_deleted = True
    payment.deleted_at = datetime.now()
    db.commit()
    return {"message": "Eliminado correctamente"}

# ENDPOINT SEGURO PARA DESCARGA DE PDF
@app.get("/download/{filename}")
async def dl(filename: str): 
    # Validar extensión
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(403, "Acceso no permitido")
    
    file_path = PDF_DIR / filename
    if not file_path.exists():
        raise HTTPException(404, "Archivo no encontrado")
        
    return FileResponse(file_path, media_type="application/pdf")

# --- HISTORIAL E INFORMES (EXCEL / VER TODOS) ---

@app.get("/api/history/student/{doc_number}")
async def get_history(doc_number: str, db: Session = Depends(get_db)):
    student = db.query(models.Student).filter(models.Student.doc_number == doc_number).first()
    if not student: raise HTTPException(404, "Estudiante no encontrado")
    
    payments = db.query(models.Payment).filter(
        models.Payment.student_name == student.full_name, models.Payment.is_deleted == False
    ).order_by(desc(models.Payment.created_at)).all()

    history = []
    for p in payments:
        det = p.month
        tipo = "Mensualidad"
        if p.extra_payment: tipo, det = "Evento", f"{p.extra_payment.event_type}: {p.extra_payment.event_name}"
        elif p.product_sale: tipo, det = "Producto", f"{p.product_sale.quantity} x {p.product_sale.product_type}"
        
        history.append({
            "fecha": p.created_at.strftime("%d/%m/%Y"), "estudiante": p.student_name,
            "factura": p.invoice_id, "tipo": tipo, "detalle": det, "valor": p.amount,
            "pdf": p.pdf_path.split("/")[-1], "invoice_id": p.invoice_id
        })
    return {"student": student.full_name, "history": history}

@app.get("/api/history/all")
async def get_all_history(db: Session = Depends(get_db)):
    """Obtiene los últimos 100 pagos registrados."""
    payments = db.query(models.Payment).filter(models.Payment.is_deleted == False).order_by(desc(models.Payment.created_at)).limit(100).all()
    history = []
    for p in payments:
        det = p.month
        tipo = "Mensualidad"
        if p.extra_payment: tipo, det = "Evento", f"{p.extra_payment.event_type}: {p.extra_payment.event_name}"
        elif p.product_sale: tipo, det = "Producto", f"{p.product_sale.quantity} x {p.product_sale.product_type}"
        
        history.append({
            "fecha": p.created_at.strftime("%d/%m/%Y"), "estudiante": p.student_name,
            "factura": p.invoice_id, "tipo": tipo, "detalle": det, "valor": p.amount,
            "pdf": p.pdf_path.split("/")[-1], "invoice_id": p.invoice_id
        })
    return {"history": history}

@app.get("/api/export/excel")
async def export_excel(db: Session = Depends(get_db)):
    """Descargar Excel con todos los pagos activos."""
    payments = db.query(models.Payment).filter(models.Payment.is_deleted == False).order_by(desc(models.Payment.created_at)).all()
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Reporte General"
    
    # AGREGADO: Columna Observación en el Excel
    headers = ["Fecha", "Factura", "Estudiante", "Acudiente", "Tipo", "Detalle", "Valor", "Email", "Observación"]
    ws.append(headers)
    
    for cell in ws[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill(start_color="1E8449", end_color="1E8449", fill_type="solid")

    for p in payments:
        det = p.month
        tipo = "Mensualidad"
        if p.extra_payment: tipo, det = "Evento", f"{p.extra_payment.event_type}: {p.extra_payment.event_name}"
        elif p.product_sale: tipo, det = "Producto", f"{p.product_sale.quantity} x {p.product_sale.product_type}"

        ws.append([
            p.created_at.strftime("%Y-%m-%d %H:%M"), p.invoice_id, p.student_name, p.guardian_name,
            tipo, det, p.amount, p.client_email, p.observation or ""
        ])

    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            try:
                if len(str(cell.value)) > max_length: max_length = len(str(cell.value))
            except: pass
        ws.column_dimensions[column].width = (max_length + 2)

    excel_stream = BytesIO()
    wb.save(excel_stream)
    excel_stream.seek(0)
    
    filename = f"Reporte_Toros_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        excel_stream, 
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
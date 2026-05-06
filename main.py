from typing import Optional
from fastapi import FastAPI, HTTPException, Depends, File, UploadFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, Column, Integer, String, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from pydantic import BaseModel
import shutil
import os

# 1. CONFIGURACIÓN DE BASE DE DATOS
# Asegúrate de que en MySQL Workbench la base de datos se llame lynk_db
DATABASE_URL = "mysql+pymysql://root:1234@localhost/lynk_db"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# 2. MODELO DE LA TABLA USUARIOS
class UsuarioDB(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(100))
    email = Column(String(100), unique=True)
    password = Column(String(255))
    carrera = Column(String(100))
    semestre = Column(Integer)
    biografia = Column(Text)
    foto_url = Column(String(255))

# Crear las tablas si no existen al arrancar
Base.metadata.create_all(bind=engine)

# 3. DEPENDENCIAS
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# 4. INICIO DE LA APP
app = FastAPI()

# CONFIGURACIÓN DE CORS (Vital para que Flutter Web funcione)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Carpeta para fotos de perfil
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
PERFILES_DIR = os.path.join(STATIC_DIR, "perfiles")

if not os.path.exists(PERFILES_DIR):
    os.makedirs(PERFILES_DIR)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Modelos Pydantic
class LoginRequest(BaseModel):
    email: str
    password: str

class InteraccionRequest(BaseModel):
    user_id: int
    target_id: int
    tipo: str

# 5. RUTAS / ENDPOINTS

@app.get("/")
def inicio():
    return {"mensaje": "API de LYNK activa y conectada a MySQL"}

# Endpoint de Login
@app.post("/login")
def login(datos: LoginRequest, db: Session = Depends(get_db)):
    usuario = db.query(UsuarioDB).filter(UsuarioDB.email == datos.email).first()
    
    if not usuario:
        raise HTTPException(status_code=401, detail="El correo no está registrado")
    
    if usuario.password != datos.password:
        raise HTTPException(status_code=401, detail="Contraseña incorrecta")
    
    return {
        "success": True, 
        "mensaje": f"¡Bienvenido, {usuario.nombre}!",
        "usuario": {
            "id": usuario.id,
            "nombre": usuario.nombre,
            "email": usuario.email,
            "foto_url": usuario.foto_url
        }
    }

# Endpoint de Registro 
@app.post("/register")
async def register(
    nombre: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    carrera: str = Form(...),
    semestre: int = Form(...),
    biografia: str = Form(...),
    foto: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db)
):
    # 1. Verificar si el correo ya existe
    existe = db.query(UsuarioDB).filter(UsuarioDB.email == email).first()
    if existe:
        raise HTTPException(status_code=400, detail="Este correo ya está registrado.")

    try:
        url_foto_db = None
        
        # 2. Solo procesar la foto si el usuario subió una
        if foto and foto.filename:
            extension = foto.filename.split(".")[-1]
            email_seguro = email.replace("@", "_").replace(".", "_")
            nombre_archivo = f"{email_seguro}_perfil.{extension}"
            ruta_foto = os.path.join(PERFILES_DIR, nombre_archivo)
            
            with open(ruta_foto, "wb") as buffer:
                shutil.copyfileobj(foto.file, buffer)
            
            # URL local para acceder a la imagen
            url_foto_db = f"http://127.0.0.1:8000/static/perfiles/{nombre_archivo}"

        # 3. Crear el nuevo registro
        nuevo_usuario = UsuarioDB(
            nombre=nombre,
            email=email,
            password=password,
            carrera=carrera,
            semestre=semestre,
            biografia=biografia,
            foto_url=url_foto_db
        )
        
        db.add(nuevo_usuario)
        db.commit()
        db.refresh(nuevo_usuario)
        
        return {
            "success": True, 
            "mensaje": "Usuario creado exitosamente", 
            "id": nuevo_usuario.id
        }

    except Exception as e:
        db.rollback()
        print(f"Error interno: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error en el servidor: {str(e)}")

@app.get("/usuario/{id}")
def obtener_usuario(id: int, db: Session = Depends(get_db)):
    usuario = db.query(UsuarioDB).filter(UsuarioDB.id == id).first()

    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    return {
        "id": usuario.id,
        "nombre": usuario.nombre,
        "email": usuario.email,
        "carrera": usuario.carrera,
        "semestre": usuario.semestre,
        "biografia": usuario.biografia,
        "foto_url": usuario.foto_url
    }

@app.get("/profiles/{user_id}")
def obtener_profiles(user_id: int, db: Session = Depends(get_db)):
    perfiles = db.query(UsuarioDB).filter(UsuarioDB.id != user_id).all()

    return [
        {
            "id": u.id,
            "name": u.nombre,
            "career": u.carrera,
            "semester": u.semestre,
            "bio": u.biografia or "",
            "imageUrl": u.foto_url or "https://via.placeholder.com/300"
        }
        for u in perfiles
    ]

@app.post("/interact")
def interactuar(datos: InteraccionRequest, db: Session = Depends(get_db)):
    existente = db.execute(
        """
        SELECT id FROM interacciones
        WHERE id_usuario_emisor = :emisor AND id_usuario_receptor = :receptor
        """,
        {"emisor": datos.user_id, "receptor": datos.target_id}
    ).fetchone()

    if existente:
        raise HTTPException(status_code=400, detail="Ya interactuaste con este usuario")

    db.execute(
        """
        INSERT INTO interacciones (id_usuario_emisor, id_usuario_receptor, tipo)
        VALUES (:emisor, :receptor, :tipo)
        """,
        {
            "emisor": datos.user_id,
            "receptor": datos.target_id,
            "tipo": datos.tipo
        }
    )

    db.commit()

    return {"success": True, "message": "Interacción guardada"}
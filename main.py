# main.py
import os
import nest_asyncio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from google.genai import types
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService

from agents.manual_agent import create_manual_agent
from agents.data_agent import create_data_agent
from agents.search_agent import create_search_agent
from agents.generator_agent import create_generator_agent
from agents.coordinator import create_coordinator

from manual_store import init_db, save_manual, search_manuals, get_manual


# ---------------------------------------------------------
# 1) GOOGLE_API_KEY para ADK
# ---------------------------------------------------------
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
if not GOOGLE_API_KEY:
    raise RuntimeError("GOOGLE_API_KEY no está definido en el entorno")

os.environ["GOOGLE_API_KEY"] = GOOGLE_API_KEY

nest_asyncio.apply()
retry = types.HttpRetryOptions(attempts=5)

# ---------------------------------------------------------
# 2) Crear agentes individuales
# ---------------------------------------------------------
manual_agent = create_manual_agent(retry)
data_agent = create_data_agent(retry)
search_agent = create_search_agent(retry)
generator_agent = create_generator_agent(retry)

# ---------------------------------------------------------
# 3) Coordinator multiagente
# ---------------------------------------------------------
coordinator = create_coordinator(
    manual_agent,
    data_agent,
    search_agent,
    generator_agent,
    retry,
)

# ---------------------------------------------------------
# 4) FastAPI app + CORS
# ---------------------------------------------------------
app = FastAPI()
init_db()  # inicializa SQLite y la carpeta manual_docs

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],      # en producción restringes
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {
        "status": "ok",
        "message": "Backend multiagente funcionando!",
        "python": os.sys.executable,
    }


# ---------------------------------------------------------
# 5) Runner + sesiones
# ---------------------------------------------------------
session_service = InMemorySessionService()
app_name = "hackathon_app"
user_id = "user"  # demo

# Memoria simple del último manual
LAST_MANUAL_TEXT: str = ""
LAST_MANUAL_TITLE: str = "Manual sin título"


# ---------------------------------------------------------
# Modelos Pydantic
# ---------------------------------------------------------
class AskPayload(BaseModel):
    question: str


class ManualStep(BaseModel):
    title: str
    description: str
    expected_output: str | None = None
    required_tools: str | None = None
    estimated_time_minutes: int | None = None
    is_critical: bool = False


class ManualCreate(BaseModel):
    title: str
    business_area: str | None = None
    requester: str | None = None
    created_by: str | None = None
    context: str | None = None
    requirements: str | None = None
    permissions: str | None = None
    outputs: str | None = None
    keywords: list[str] = []
    steps: list[ManualStep] = []


# ---------------------------------------------------------
# 6) Endpoint principal para el front
# ---------------------------------------------------------
@app.post("/ask")
async def ask(payload: AskPayload):
    """
    Chat principal.

    - Si el usuario dice "guardar / guardalo / gurdalo / genera el documento":
        -> NO llamamos al coordinador
        -> Usamos el último manual en memoria y lo guardamos (SQLite + HTML)
        -> Respondemos con un mensaje corto de confirmación
    - En cualquier otro caso:
        -> Hablamos con el coordinador (ADK)
        -> Guardamos la respuesta completa como "último manual"
    """
    global LAST_MANUAL_TEXT, LAST_MANUAL_TITLE

    q_lower = payload.question.lower()

    tokens_guardar = ["guardar", "guarda", "guardes", "guardalo", "guárdalo", "gurdalo"]
    extra_frases = [
        "genera el documento",
        "genera el doc",
        "genera el documento del manual",
        "genera el html",
        "genera el html del manual",
    ]

    is_guardar_command = False
    if any(tok in q_lower for tok in tokens_guardar) or any(
        frase in q_lower for frase in extra_frases
    ):
        is_guardar_command = True

    if "no guardar" in q_lower or "no lo guardes" in q_lower:
        is_guardar_command = False

    # -------------------------------------------------
    # 6.a) Caso "GUARDAR MANUAL" → NO llamamos al agente
    # -------------------------------------------------
    if is_guardar_command:
        if LAST_MANUAL_TEXT:
            manual_struct = {
                "title": LAST_MANUAL_TITLE,
                "business_area": None,
                "requester": user_id,
                "created_by": "manual_agent",
                "context": LAST_MANUAL_TEXT[:500],  # un resumen corto
                "requirements": "",
                "permissions": "",
                "outputs": "",
                "keywords": ["manual_ai", "demo"],
                "steps": [
                    {
                        "title": "Manual completo",
                        "description": LAST_MANUAL_TEXT,
                        "expected_output": "",
                        "required_tools": "",
                        "estimated_time_minutes": 0,
                        "is_critical": False,
                    }
                ],
            }
            manual_id = save_manual(manual_struct)
            print(f"[MANUAL] Guardado en BD y HTML como {manual_id}")

            answer = (
                f"✅ He guardado el manual **{LAST_MANUAL_TITLE}** "
                f"con ID **{manual_id}**. Se generó el HTML en `manual_docs`.\n\n"
                "Puedes seguir conversando o crear/editar otro manual."
            )
        else:
            answer = (
                "⚠️ Todavía no tengo ningún manual completo en memoria para guardar.\n\n"
                "Primero pídele al agente que genere el manual (por ejemplo, "
                "\"créame un manual para X\"), revisa el contenido, y luego vuelve a decir "
                "\"guardar\"."
            )

        return {"answer": answer}

    # -------------------------------------------------
    # 6.b) Caso normal → hablar con el coordinador ADK
    # -------------------------------------------------
    session_id = "session_x"

    existing = await session_service.get_session(
        user_id=user_id,
        session_id=session_id,
        app_name=app_name,
    )
    if not existing:
        await session_service.create_session(
            user_id=user_id,
            session_id=session_id,
            app_name=app_name,
        )

    runner = Runner(
        agent=coordinator,
        app_name=app_name,
        session_service=session_service,
    )

    msg = types.Content(parts=[types.Part(text=payload.question)])
    final_text = ""

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=msg,
    ):
        if event.is_final_response() and event.content:
            for part in event.content.parts:
                if hasattr(part, "text") and part.text:
                    final_text += part.text

    # Guardar la última respuesta como "último manual"
    if final_text:
        LAST_MANUAL_TEXT = final_text

        title = None
        for line in final_text.splitlines():
            if line.strip().startswith("#"):
                title = line.lstrip("#").strip()
                if title:
                    break

        if title:
            LAST_MANUAL_TITLE = title
        else:
            LAST_MANUAL_TITLE = "Manual sin título"

        print(f"[MANUAL] Capturado en memoria: {LAST_MANUAL_TITLE}")

    return {"answer": final_text}


# ---------------------------------------------------------
# 7) Endpoints para CRUD básico de manuales
# ---------------------------------------------------------
@app.post("/manuals")
def create_manual(manual: ManualCreate):
    manual_struct = manual.dict()
    manual_struct["steps"] = [s.dict() for s in manual.steps]
    manual_id = save_manual(manual_struct)
    return {"manual_id": manual_id}


@app.get("/manuals")
def list_manuals(q: str | None = None):
    if not q:
        q = ""
    results = search_manuals(q)
    return {"results": results}


@app.get("/manuals/{manual_id}")
def get_manual_detail(manual_id: str):
    manual = get_manual(manual_id)
    if not manual:
        return {"error": "Manual no encontrado"}
    return manual

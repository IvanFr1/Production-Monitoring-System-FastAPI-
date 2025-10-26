import os
from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from Production_monitoring.views import imm_views, mould_views, loader_views

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

app = FastAPI(title='Production Overview')

app.include_router(imm_views.router)
app.include_router(mould_views.router)
app.include_router(loader_views.router)

@app.get("/")
def home(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})
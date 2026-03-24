from fastapi import FastAPI
from .db import engine
from . import models
from .api import router as api_router

app = FastAPI()


@app.on_event("startup")
def startup():
    # ensure database tables exist
    models.Base.metadata.create_all(bind=engine)


app.include_router(api_router)
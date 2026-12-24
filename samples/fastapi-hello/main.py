"""Minimal FastAPI sample application for CloudDeploy."""

import os

from fastapi import FastAPI

app = FastAPI(title="CloudDeploy FastAPI Sample")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": os.getenv("APP_VERSION", "v1")}


@app.get("/")
def root() -> dict[str, str | bool]:
    # Never return secret values in HTTP responses.
    return {
        "version": os.getenv("APP_VERSION", "v1"),
        "greeting": os.getenv("APP_GREETING", "hello-from-fastapi"),
        "secret_configured": bool(os.getenv("APP_SECRET")),
    }

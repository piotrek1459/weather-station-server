import os
from datetime import datetime, timezone, timedelta
from typing import Set

from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import select

import plotly.graph_objects as go

from db import Base, engine, get_db
from models import Measurement

# --- Security config
API_KEY = os.environ.get("API_KEY", "")
ALLOWED_DEVICE_IDS: Set[str] = set(
    filter(None, [x.strip() for x in os.environ.get("ALLOWED_DEVICE_IDS", "").split(",")])
)

if not API_KEY:
    # fail fast - never run without auth
    raise RuntimeError("API_KEY is not set")

app = FastAPI(title="Weather Station Server")

# Create tables at startup
Base.metadata.create_all(bind=engine)


class MeasurementIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)
    ts: datetime
    temperature_c: float
    humidity_rh: float
    pressure_hpa: float
    gas_ohms: int


def require_api_key(request: Request):
    key = request.headers.get("X-API-Key")
    if key != API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")


def require_allowed_device(device_id: str):
    # If allowlist is empty -> allow all (but you should keep it set in prod)
    if ALLOWED_DEVICE_IDS and device_id not in ALLOWED_DEVICE_IDS:
        raise HTTPException(status_code=403, detail="Device not allowed")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/measurements")
def ingest(m: MeasurementIn, request: Request, db: Session = Depends(get_db)):
    require_api_key(request)
    require_allowed_device(m.device_id)

    ts_utc = m.ts.astimezone(timezone.utc)

    row = Measurement(
        device_id=m.device_id,
        ts=ts_utc,
        temperature_c=m.temperature_c,
        humidity_rh=m.humidity_rh,
        pressure_hpa=m.pressure_hpa,
        gas_ohms=m.gas_ohms,
    )
    db.add(row)
    db.commit()
    return {"status": "ok"}


@app.get("/api/latest")
def latest(device_id: str = "rpi-weather", db: Session = Depends(get_db)):
    require_allowed_device(device_id)

    stmt = (
        select(
            Measurement.ts,
            Measurement.temperature_c,
            Measurement.humidity_rh,
            Measurement.pressure_hpa,
            Measurement.gas_ohms,
        )
        .where(Measurement.device_id == device_id)
        .order_by(Measurement.ts.desc())
        .limit(1)
    )
    row = db.execute(stmt).first()
    if not row:
        return {"device_id": device_id, "data": None}

    ts, t, h, p, g = row
    return {
        "device_id": device_id,
        "ts": ts.isoformat(),
        "temperature_c": t,
        "humidity_rh": h,
        "pressure_hpa": p,
        "gas_ohms": g,
    }


@app.get("/", response_class=HTMLResponse)
def dashboard(device_id: str = "rpi-weather", hours: int = 24, db: Session = Depends(get_db)):
    require_allowed_device(device_id)

    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    stmt = (
        select(
            Measurement.ts,
            Measurement.temperature_c,
            Measurement.humidity_rh,
            Measurement.pressure_hpa,
            Measurement.gas_ohms,
        )
        .where(Measurement.device_id == device_id)
        .where(Measurement.ts >= since)
        .order_by(Measurement.ts.asc())
    )
    rows = db.execute(stmt).all()

    if not rows:
        return f"""
        <html>
          <head><meta name="viewport" content="width=device-width, initial-scale=1" /></head>
          <body style="font-family: sans-serif; margin: 16px;">
            <h2>Weather Dashboard</h2>
            <p>No data yet for device_id=<b>{device_id}</b> (last {hours}h)</p>
            <p>Tip: Try another device or wait for data.</p>
          </body>
        </html>
        """

    ts = [r[0].isoformat() for r in rows]
    temp = [r[1] for r in rows]
    hum = [r[2] for r in rows]
    pres = [r[3] for r in rows]
    gas = [r[4] for r in rows]

    # Last reading block
    last_ts, last_temp, last_hum, last_pres, last_gas = rows[-1][0], rows[-1][1], rows[-1][2], rows[-1][3], rows[-1][4]
    summary = f"""
    <div style="margin-top:10px; padding:12px; border:1px solid #ddd; border-radius:12px;">
      <b>Last reading</b> ({last_ts.isoformat()} UTC):
      <ul style="margin:8px 0 0 18px;">
        <li>Temp: {last_temp:.2f} °C</li>
        <li>Humidity: {last_hum:.2f} %</li>
        <li>Pressure: {last_pres:.2f} hPa</li>
        <li>Gas: {last_gas} Ω</li>
      </ul>
    </div>
    """

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ts, y=temp, name="Temp (°C)", mode="lines+markers"))
    fig.add_trace(go.Scatter(x=ts, y=hum, name="Humidity (%)", yaxis="y2", mode="lines+markers"))
    fig.add_trace(go.Scatter(x=ts, y=pres, name="Pressure (hPa)", yaxis="y3", mode="lines+markers"))
    fig.add_trace(go.Scatter(x=ts, y=gas, name="Gas (Ω)", yaxis="y4", mode="lines+markers"))

    fig.update_layout(
        title=f"Weather Station – {device_id} – last {hours}h",
        xaxis=dict(title="Time (UTC)"),
        yaxis=dict(title="Temp (°C)"),
        yaxis2=dict(title="Humidity (%)", overlaying="y", side="right"),
        yaxis3=dict(title="Pressure (hPa)", anchor="free", overlaying="y", side="left", position=0.05),
        yaxis4=dict(title="Gas (Ω)", anchor="free", overlaying="y", side="right", position=0.95),
        legend=dict(orientation="h"),
        margin=dict(l=40, r=40, t=60, b=40),
    )

    # If you ever have CDN issues on a locked-down network:
    # html = fig.to_html(full_html=False, include_plotlyjs=True)
    html = fig.to_html(full_html=False, include_plotlyjs="cdn")

    return f"""
    <html>
      <head>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>Weather Dashboard</title>
      </head>
      <body style="font-family: sans-serif; margin: 16px;">
        <div style="display:flex; gap:12px; align-items:baseline; flex-wrap:wrap;">
          <h2 style="margin:0;">Weather Dashboard</h2>
          <div>device_id=<b>{device_id}</b></div>
          <div>range=<b>{hours}h</b></div>
        </div>
        <p style="opacity:0.7;margin-top:6px;">
          Tip: change URL params: <code>?device_id=rpi-weather&hours=72</code>
        </p>
        {summary}
        <div style="margin-top: 12px;">
          {html}
        </div>
      </body>
    </html>
    """

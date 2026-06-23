"""gme — CLI per le API del GME (prezzi MGP/PUN, quote, capture price FV)."""

from __future__ import annotations

import calendar
import csv
import json
from pathlib import Path

import typer

from . import capture as cap
from . import zones as zmod
from .client import GMEClient, GMEError

app = typer.Typer(
    add_completion=False,
    help="CLI per le API del GME (Gestore Mercati Energetici). "
    "Credenziali via env GME_LOGIN / GME_PASSWORD o opzioni --login/--password.",
)


def _client(login, password):
    return GMEClient(login=login, password=password)


def _months(year):
    for month in range(1, 13):
        last = calendar.monthrange(year, month)[1]
        yield f"{year}{month:02d}01", f"{year}{month:02d}{last:02d}"


def _login_opt():
    return typer.Option(None, "--login", envvar="GME_LOGIN", help="Login GME (o env GME_LOGIN).")


def _pwd_opt():
    return typer.Option(None, "--password", envvar="GME_PASSWORD", help="Password GME (o env GME_PASSWORD).")


@app.command()
def auth(login: str = _login_opt(), password: str = _pwd_opt()):
    """Verifica le credenziali ottenendo un token JWT."""
    try:
        _client(login, password).authenticate()
    except GMEError as exc:
        typer.secho(str(exc), fg="red")
        raise typer.Exit(1)
    typer.secho("Autenticazione OK.", fg="green")


@app.command()
def quotas(login: str = _login_opt(), password: str = _pwd_opt()):
    """Mostra lo stato delle quote d'uso (GetMyQuotas)."""
    try:
        result = _client(login, password).get_quotas()
    except GMEError as exc:
        typer.secho(str(exc), fg="red")
        raise typer.Exit(1)
    typer.echo(json.dumps(result, indent=2, ensure_ascii=False))


@app.command()
def zones():
    """Elenca le zone di mercato e la mappatura regione -> zona."""
    typer.echo("Zone di mercato: " + ", ".join(zmod.ZONES))
    typer.echo("Regioni:")
    for region, zone in sorted(zmod.REGION_ZONE.items()):
        typer.echo(f"  {region:24} -> {zone}")


@app.command()
def prices(
    year: int = typer.Option(2025, help="Anno (scarica gennaio-dicembre)."),
    zone: str = typer.Option("NORD", help="Zona di mercato (Padova/Veneto = NORD)."),
    segment: str = typer.Option("MGP", help="Comparto (MGP, MI-A1, ...)."),
    granularity: str = typer.Option(
        "PT60", help="PT60/PT30/PT15 (PT30 e PT15 solo MGP e dal 01/10/2025)."
    ),
    include_pun: bool = typer.Option(True, help="Salva anche la serie PUN."),
    out: Path = typer.Option(None, help="CSV di output (default prezzi_<segment>_<year>_<zone>.csv)."),
    login: str = _login_opt(),
    password: str = _pwd_opt(),
):
    """Scarica i prezzi orari (ME_ZonalPrices) di un anno e li salva in CSV."""
    client = _client(login, password)
    out = out or Path(f"prezzi_{segment}_{year}_{zone}.csv")
    keep = {zone.upper(), "PUN"} if include_pun else {zone.upper()}
    rows = []
    try:
        for start, end in _months(year):
            recs = client.zonal_prices(start, end, segment=segment, granularity=granularity)
            for rec in recs:
                if str(rec.get("Zone", "")).upper() in keep:
                    rows.append(
                        (int(rec["FlowDate"]), int(rec["Hour"]), str(rec["Zone"]).upper(), float(rec["Price"]))
                    )
            typer.echo(f"  {year}-{start[4:6]}: {len(recs)} record")
    except GMEError as exc:
        typer.secho(str(exc), fg="red")
        raise typer.Exit(1)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["FlowDate", "Hour", "Zone", "Price"])
        writer.writerows(rows)
    typer.secho(f"Salvati {len(rows)} record in {out}", fg="green")


@app.command()
def capture(
    year: int = typer.Option(2025, help="Anno."),
    zone: str = typer.Option("NORD", help="Zona dell'impianto (Padova/Veneto = NORD)."),
    annual_mwh: float = typer.Option(1100.0, help="Produzione annua in MWh."),
    profile: str = typer.Option("vertical", help="Profilo: vertical | south."),
    strike: float = typer.Option(80.0, help="Strike FER X di confronto (EUR/MWh)."),
    prices_csv: Path = typer.Option(None, help="Usa un CSV gia' scaricato invece di interrogare l'API."),
    segment: str = typer.Option("MGP", help="Comparto."),
    login: str = _login_opt(),
    password: str = _pwd_opt(),
):
    """Calcola il capture price reale pesando i prezzi orari col profilo di produzione."""
    if profile not in cap.PROFILES:
        typer.secho(f"Profilo non valido: {profile} (usa vertical o south).", fg="red")
        raise typer.Exit(1)

    if prices_csv:
        with prices_csv.open(encoding="utf-8") as fh:
            recs = list(csv.DictReader(fh))
    else:
        client = _client(login, password)
        recs = []
        try:
            for start, end in _months(year):
                recs.extend(client.zonal_prices(start, end, segment=segment))
        except GMEError as exc:
            typer.secho(str(exc), fg="red")
            raise typer.Exit(1)

    res = cap.capture_price(recs, zone, profile=profile)
    cp, base = res["capture"], res["baseload"]
    typer.echo(f"Capture price {year} - profilo {profile} - zona {zone}")
    typer.echo(f"  baseload (media aritmetica) : {base:8.2f} EUR/MWh")
    typer.echo(f"  capture                     : {cp:8.2f} EUR/MWh  ->  {cp * annual_mwh:,.0f} EUR/anno")
    typer.echo(f"  capture ratio               : {res['ratio'] * 100:6.1f}% del baseload")
    typer.echo(f"  FER X (strike {strike:.0f})           : {strike:8.2f} EUR/MWh  ->  {strike * annual_mwh:,.0f} EUR/anno")
    delta = (cp - strike) * annual_mwh
    typer.secho(f"  mercato vs FER X            : {delta:+,.0f} EUR/anno", fg=("green" if delta >= 0 else "red"))


@app.command()
def raw(
    dataname: str = typer.Argument(..., help="Es. ME_ZonalPrices."),
    segment: str = typer.Argument(..., help="Es. MGP."),
    start: int = typer.Argument(..., help="Data inizio yyyyMMdd."),
    end: int = typer.Argument(..., help="Data fine yyyyMMdd."),
    platform: str = typer.Option("PublicMarketResults", help="Platform."),
    attributes: str = typer.Option("{}", help="JSON degli Attributes."),
    login: str = _login_opt(),
    password: str = _pwd_opt(),
):
    """Chiamata generica a RequestData; stampa i record JSON."""
    client = _client(login, password)
    try:
        recs = client.request_data(
            dataname, segment, start, end, attributes=json.loads(attributes), platform=platform
        )
    except GMEError as exc:
        typer.secho(str(exc), fg="red")
        raise typer.Exit(1)
    typer.echo(json.dumps(recs, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    app()

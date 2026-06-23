"""Client per le API REST del GME (Gestore Mercati Energetici).

Endpoint verificati sul Manuale tecnico GME (rev. 15/10/2025):

    BASE = https://api.mercatoelettrico.org/request
    POST /api/v1/Auth          {"Login","Password"}            -> {Success, token (JWT), Reason}
    POST /api/v1/RequestData   Authorization: Bearer <jwt>     -> {ContentResponse: base64(zip(json)), ...}
    GET  /api/v1/GetMyQuotas   Authorization: Bearer <jwt>     -> stato quote/limiti

La risposta dati ha ``ContentResponse`` = stringa base64 di un .zip che contiene un .json.

Solo stdlib (urllib): nessuna dipendenza HTTP esterna.
"""

from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
import zipfile

BASE = "https://api.mercatoelettrico.org/request"


class GMEError(RuntimeError):
    """Errore applicativo o di trasporto verso le API GME."""


class GMEClient:
    def __init__(self, login=None, password=None, base=BASE, timeout=120):
        self.login = login or os.environ.get("GME_LOGIN")
        self.password = password or os.environ.get("GME_PASSWORD")
        self.base = base.rstrip("/")
        self.timeout = timeout
        self._token = None

    # ------------------------------------------------------------------ low level
    def _request(self, path, method="POST", body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:500]
            raise GMEError(f"HTTP {exc.code} su {path}: {detail}") from None
        except urllib.error.URLError as exc:
            raise GMEError(f"Errore di rete su {path}: {exc.reason}") from None

    # ------------------------------------------------------------------ auth
    def authenticate(self):
        if not self.login or not self.password:
            raise GMEError(
                "Credenziali mancanti: imposta GME_LOGIN e GME_PASSWORD "
                "(oppure passa --login/--password)."
            )
        res = self._request("/api/v1/Auth", body={"Login": self.login, "Password": self.password})
        if not res.get("Success"):
            raise GMEError(f"Autenticazione fallita: {res.get('Reason')}")
        self._token = res["token"]
        return self._token

    @property
    def token(self):
        return self._token or self.authenticate()

    # ------------------------------------------------------------------ data
    @staticmethod
    def _decode(content_b64):
        """ContentResponse -> lista di record (dict). base64 -> zip -> json."""
        raw = base64.b64decode(content_b64)
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            payload = json.loads(zf.read(zf.namelist()[0]).decode("utf-8"))
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for value in payload.values():
                if isinstance(value, list) and value and isinstance(value[0], dict):
                    return value
            return [payload]
        return []

    def request_data(self, dataname, segment, start, end, attributes=None,
                     platform="PublicMarketResults"):
        body = {
            "Platform": platform,
            "Segment": segment,
            "DataName": dataname,
            "IntervalStart": str(start),
            "IntervalEnd": str(end),
            "Attributes": attributes or {},
        }
        res = self._request("/api/v1/RequestData", body=body, token=self.token)
        content = res.get("ContentResponse")
        if not content:
            raise GMEError(f"Nessun dato nella risposta: {json.dumps(res)[:300]}")
        return self._decode(content)

    def get_quotas(self):
        return self._request("/api/v1/GetMyQuotas", method="GET", token=self.token)

    # ------------------------------------------------------------------ helper prezzi
    def zonal_prices(self, start, end, segment="MGP", granularity="PT60"):
        """ME_ZonalPrices: prezzi orari per zona (e PUN, campo Zone='PUN', solo MGP).

        granularity PT30/PT15 valida solo per MGP e solo dal 01/10/2025; per date
        precedenti usare PT60 (oraria) o lasciare None.
        """
        attrs = {"GranularityType": granularity} if granularity else {}
        return self.request_data("ME_ZonalPrices", segment, start, end, attributes=attrs)

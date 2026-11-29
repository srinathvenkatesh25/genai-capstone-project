"""Kroger as a shopping Site (the same protocol as instacart.py), over the Kroger Public API.

Differences from Instacart that the shopper has to know about, exposed as attributes:
- stages_adds = True: add() only records the choice. Nothing reaches Kroger until submit(), which shows the
  customer the exact products, quantities and prices and sends them in one request only after a "yes".
- cart_readable = False: Kroger's public Cart API can add items but can't list or remove them. cart_lines()
  therefore returns what Kroger *accepted* from this run, never what the cart really holds, and the report is
  marked cart_verified=False. clear_cart() is impossible.
- One store per run: a Kroger account has a single cart, so list_stores() returns exactly one store: the
  KROGER_LOCATION_ID if set, else the nearest store to the plan's ZIP whose catalogue has online prices
  (small-format banners such as Ruler Foods return products without prices, or none).

Duplicate protection: every product sent is recorded in the kroger_cart_submissions ledger before the
request goes out. A product pending, submitted or of unknown outcome for this run is never sent again, and a
request whose outcome is unknown is never retried (see kroger_api.cart_add).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app import db
from app.config import get_settings
from app.hitl import events
from app.hitl.events import Emit
from app.models import MealSpec
from app.shopping.instacart import Candidate, CartEntry
from app.shopping.kroger_api import KrogerAuthRequired, KrogerClient, KrogerError
from app.shopping.kroger_auth import TokenStore, customer_token
from app.shopping.packs import parse_size
from app.shopping.session import Ask

MAX_STORE_PROBES = 5
CONNECT_ATTEMPTS = 3
SEARCH_CONCURRENCY = 4
RECENT_DAYS = 7
UPC_RE = re.compile(r"^\d{13}$")

# Kroger writes some sizes with UN/CEFACT unit codes ("14 onz", "5 lbr"); packs.parse_size reads words.
_UNIT_CODES = {"onz": "oz", "oza": "fl oz", "lbr": "lb", "grm": "g", "kgm": "kg", "ltr": "l", "mlt": "ml",
               "gll": "gal", "ea": "each"}


class KrogerStoreNotFound(KrogerError):
    pass


def normalize_size(size: str) -> str:
    return re.sub(r"\b(" + "|".join(_UNIT_CODES) + r")\b", lambda m: _UNIT_CODES[m.group(1)], size.lower()).strip()


def pack_grams(size: str, item: str) -> float | None:
    return parse_size(normalize_size(size), item) if size else None


def best_price(price: dict[str, Any] | None) -> float | None:
    """The price the customer would pay today: the promo price when it is lower, else the regular one."""
    if not price:
        return None
    regular, promo = price.get("regular") or 0, price.get("promo") or 0
    if promo and (not regular or promo < regular):
        return float(promo)
    return float(regular) if regular else None


@dataclass
class KrogerProduct:
    upc: str
    name: str
    size: str
    price: float | None
    pack_grams: float | None


def to_candidate(index: int, product: dict[str, Any], item: str, modality: str,
                 taken: set[str]) -> tuple[Candidate, KrogerProduct] | None:
    """One Products API record → (Candidate for the picker, what add() needs). None if it has no usable UPC.

    In stock means Kroger shows a price at this store, it isn't temporarily out of stock, and the chosen
    fulfilment (curbside for PICKUP, delivery for DELIVERY) is offered.
    """
    upc = str(product.get("upc") or product.get("productId") or "")
    if not UPC_RE.match(upc):
        return None
    info = (product.get("items") or [{}])[0]
    size = str(info.get("size") or "")
    name = str(product.get("description") or upc).strip()
    if name in taken:                          # names must be unique: add() looks products up by name
        name = f"{name} ({size or upc})"
    taken.add(name)
    price = best_price(info.get("price"))
    stock = (info.get("inventory") or {}).get("stockLevel")
    fulfil = info.get("fulfillment") or {}
    offered = fulfil.get("delivery") if modality == "DELIVERY" else fulfil.get("curbside")
    grams = pack_grams(size, item)
    cand = Candidate(index=index, name=name, size=size, price=price, pack_grams=grams, unit="ct",
                     in_stock=price is not None and stock != "TEMPORARILY_OUT_OF_STOCK" and bool(offered))
    return cand, KrogerProduct(upc, name, size, price, grams)


def store_label(loc: dict[str, Any]) -> str:
    a = loc.get("address") or {}
    where = ", ".join(x for x in (a.get("addressLine1"), a.get("city")) if x)
    return f"{loc.get('name') or loc.get('locationId')}" + (f" ({where})" if where else "")


@dataclass
class KrogerSite:
    client: KrogerClient
    spec: MealSpec
    run_id: str
    modality: str = "PICKUP"
    delivery_zip: str | None = None        # Kroger has no saved delivery address to compare with
    stages_adds: bool = True
    cart_readable: bool = False
    retailer: str = "kroger"
    retailer_name: str = "Kroger"
    batch_size: int = 6
    _products: dict[tuple[str, str], KrogerProduct] = field(default_factory=dict)
    _staged: dict[tuple[str, str], tuple[KrogerProduct, int]] = field(default_factory=dict)  # (upc, query) →
    _outcome: dict[str, str] = field(default_factory=dict)       # upc → ledger status after submit
    _store_names: dict[str, str] = field(default_factory=dict)
    _store: str | None = None
    _submitted: bool = False

    # --- Site protocol ------------------------------------------------------------------------------------

    async def list_stores(self) -> list[tuple[str, str]]:
        fixed = get_settings().kroger_location_id.strip()
        if fixed:
            try:
                loc = await self.client.location(fixed)
            except KrogerError as e:
                raise KrogerStoreNotFound(f"KROGER_LOCATION_ID {fixed} isn't a Kroger store ({e}).") from None
            chosen = (fixed, store_label(loc) if loc else fixed)
        else:
            chosen = await self._nearest_online_store()
        self._store = chosen[0]
        self._store_names[chosen[0]] = chosen[1]
        return [chosen]

    async def _nearest_online_store(self) -> tuple[str, str]:
        radius = get_settings().kroger_search_radius_mi
        locs = await self.client.locations_near(self.spec.zip_code, radius, limit=10)
        for loc in [x for x in locs if x.get("locationId")][:MAX_STORE_PROBES]:
            probe = await self.client.products("milk", loc["locationId"], limit=3)
            if any(best_price((p.get("items") or [{}])[0].get("price")) for p in probe):
                return loc["locationId"], store_label(loc)
        raise KrogerStoreNotFound(f"No Kroger store with online prices within {radius} miles of {self.spec.zip_code}"
                                  f" ({len(locs)} store(s) checked). Set KROGER_LOCATION_ID or KROGER_SEARCH_RADIUS_MI.")

    async def search(self, store: str, query: str, item: str, limit: int = 8) -> list[Candidate]:
        products = await self.client.products(query, store, limit)
        taken: set[str] = set()
        out: list[Candidate] = []
        for p in products:
            pair = to_candidate(len(out), p, item, self.modality, taken)
            if pair:
                out.append(pair[0])
                self._products[(store, pair[0].name)] = pair[1]
        return out

    async def search_batch(self, store: str, requests: list[tuple[str, str]]) -> list[list[Candidate]]:
        gate = asyncio.Semaphore(SEARCH_CONCURRENCY)

        async def one(query: str, item: str) -> list[Candidate]:
            async with gate:
                return await self.search(store, query, item)
        return list(await asyncio.gather(*(one(q, i) for q, i in requests)))

    async def add(self, store: str, query: str, product_name: str, packs: int) -> float:
        """Record the choice; nothing is sent to Kroger until submit(). Repeating a call doesn't add twice."""
        if self._submitted:
            raise LookupError(f"Couldn't add {product_name}: the Kroger cart request was already sent")
        product = self._products.get((store, product_name))
        if product is None:
            raise LookupError(f"'{product_name}' wasn't in Kroger's results for '{query}'")
        self._staged[(product.upc, query)] = (product, max(1, int(packs)))
        return float(max(1, int(packs)))

    async def cart_lines(self, store: str) -> list[CartEntry]:
        """What Kroger accepted from this run (not the real cart: the API can't read it). Empty before submit()."""
        return [CartEntry(name=r["product"].name, size=r["product"].size,
                          line_price=round(r["product"].price * r["quantity"], 2) if r["product"].price else None,
                          quantity=float(r["quantity"]), unit="ct")
                for r in self._rows() if self._outcome.get(r["upc"]) == "submitted"]

    async def clear_cart(self, store: str) -> None:
        raise KrogerError("Kroger's API can't empty a cart. Remove items yourself on kroger.com.")

    # --- the one write ------------------------------------------------------------------------------------

    def _rows(self) -> list[dict[str, Any]]:
        """Staged choices merged per UPC (two grocery items can pick the same product)."""
        merged: dict[str, dict[str, Any]] = {}
        for (upc, _), (product, qty) in self._staged.items():
            row = merged.setdefault(upc, {"upc": upc, "product": product, "product_name": product.name, "quantity": 0})
            row["quantity"] += qty
        return list(merged.values())

    async def submit(self, ask: Ask, emit: Emit, rid: str) -> list[str]:
        """Ask the customer to approve the exact list, then send it to Kroger in one request. Returns notes."""
        if self._submitted:
            raise RuntimeError("submit() runs once per shop step")
        self._submitted = True
        store = self._store or ""
        store_name = self._store_names.get(store, store)
        user = self.spec.user_id
        notes = ["Kroger's API can add to your cart but can't show or empty it, so MealCart can't see items "
                 "already in your Kroger cart. Check kroger.com/cart before you check out."]
        rows = self._rows()
        if not rows:
            return notes

        # Never send a product twice in one run, even if this step is repeated.
        before = await db.kroger_submissions(self.run_id)
        again = [r for r in rows if before.get(r["upc"], {}).get("status") in db.KROGER_BLOCKING]
        for r in again:
            self._outcome[r["upc"]] = before[r["upc"]]["status"]
        if again:
            notes.append("Already sent to Kroger in this run, not sent again: "
                         + ", ".join(r["product_name"] for r in again))
        rows = [r for r in rows if r not in again]
        if not rows:
            return notes

        since = (datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)).isoformat()
        earlier = await db.kroger_recent_elsewhere(user, self.run_id, since)
        if earlier:
            notes.append(f"Earlier MealCart runs sent {earlier} product(s) to your Kroger cart in the last "
                         f"{RECENT_DAYS} days. They may still be there; remove duplicates on kroger.com.")

        priced = [r for r in rows if r["product"].price is not None]
        total = sum(r["product"].price * r["quantity"] for r in priced)
        lines = "\n".join(
            f"• {r['product_name']} ({r['product'].size or '?'}) × {r['quantity']}"
            + (f" — ${r['product'].price * r['quantity']:.2f}" if r["product"].price is not None else "")
            for r in rows)
        prompt = (f"Send {len(rows)} item{'s' if len(rows) != 1 else ''} to your Kroger cart at {store_name} for "
                  f"{self.modality.lower()}?\n{lines}\nAbout ${total:.2f} before tax and fees"
                  + (f" ({len(rows) - len(priced)} without a price)" if len(priced) < len(rows) else "")
                  + ". Kroger's API can't show or undo cart changes, so check your cart on kroger.com. (yes/no)")
        await emit(events.progress(rid, "shop", f"Waiting for your OK to send {len(rows)} items to Kroger"))
        answer = await ask("kroger_cart_approval", prompt, None)
        if not str(answer).strip().lower().startswith(("y", "approve", "send")):
            await db.kroger_record(self.run_id, user, rows, "declined", None, store, self.modality)
            for r in rows:
                self._outcome[r["upc"]] = "declined"
            notes.append("You chose not to send the list to Kroger. Nothing was added to your Kroger cart.")
            await emit(events.progress(rid, "shop", "Not sent to Kroger: you declined"))
            return notes

        claimed = set(await db.kroger_claim(self.run_id, user, rows, store, self.modality))
        rows = [r for r in rows if r["upc"] in claimed]
        if not rows:
            return notes
        result_outcome, detail = await self._send(rows)
        await db.kroger_record(self.run_id, user, rows, result_outcome, detail, store, self.modality)
        for r in rows:
            self._outcome[r["upc"]] = result_outcome
        n = len(rows)
        message = {
            "submitted": f"Sent {n} item(s) to your Kroger cart at {store_name}. Kroger accepted them, but its API "
                         "can't show the cart: open kroger.com/cart to confirm before you check out.",
            "unknown": f"Kroger didn't confirm the request for {n} item(s) ({detail}). They may or may not be in "
                       "your cart. MealCart won't send them again; check kroger.com/cart.",
            "rejected": f"Kroger refused the request ({detail}). Nothing was added to your Kroger cart.",
            "not_sent": f"Nothing was sent to Kroger ({detail}).",
        }[result_outcome]
        notes.append(message)
        await emit(events.progress(rid, "shop", message))
        return notes

    async def _send(self, rows: list[dict[str, Any]]) -> tuple[str, str]:
        """One PUT. A 401 refreshes the customer token and tries once more (Kroger did nothing on a 401)."""
        items = [{"upc": r["upc"], "quantity": int(r["quantity"]), "modality": self.modality} for r in rows]
        try:
            token = await customer_token(self.client, self.spec.user_id)
            result = await self.client.cart_add(token, items)
            if result.outcome == "not_sent" and result.detail.startswith("auth"):
                token = await customer_token(self.client, self.spec.user_id, force_refresh=True)
                result = await self.client.cart_add(token, items)
        except KrogerError as e:
            # Only customer_token() raises here (sign-in refused, or Kroger's token service unreachable), and
            # it runs before each PUT, so the request that failed this way was never sent.
            return "not_sent", str(e)
        return result.outcome, result.detail


@asynccontextmanager
async def open_kroger(spec: MealSpec, ask: Ask, run_id: str | None = None,
                      client: KrogerClient | None = None) -> AsyncIterator[KrogerSite]:
    """Make sure the customer has connected Kroger (asking them to if not), then yield the site."""
    settings = get_settings()
    client = client or KrogerClient(settings)
    try:
        store = TokenStore(spec.user_id, settings)
        for attempt in range(CONNECT_ATTEMPTS + 1):
            if store.connected():
                break
            if attempt == CONNECT_ATTEMPTS:
                raise KrogerAuthRequired("Kroger still isn't connected, so nothing was added to a cart.")
            answer = await ask("kroger_connect",
                               "MealCart needs your permission to add to your Kroger cart. Click Connect Kroger, "
                               "sign in on kroger.com and approve, then choose I've connected. (done/cancel)", None)
            if str(answer).strip().lower().startswith("cancel"):
                raise KrogerAuthRequired("You didn't connect Kroger, so nothing was added to a cart.")
        modality = settings.kroger_modality.upper() if settings.kroger_modality.upper() in ("PICKUP", "DELIVERY") \
            else "PICKUP"
        yield KrogerSite(client, spec, run_id or f"cli_{uuid.uuid4().hex[:12]}", modality=modality)
    finally:
        await client.aclose()

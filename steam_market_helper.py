#!/usr/bin/env python3
"""
Steam Market Helper
-------------------
Scan your Steam inventories, find items worth a chosen price range, and
(optionally) list them on the Steam Community Market.

Your cookies are NEVER saved to disk. Nothing is listed until you select items
and confirm. Every listing must still be approved in the Steam Mobile app.

Not affiliated with Valve or Steam. Use at your own risk.
"""
import html
import json
import os
import queue
import re
import sys
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import messagebox, ttk

try:
    import requests
except ImportError:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror(
        "Missing package",
        "The 'requests' package is not installed.\n\n"
        "Open a terminal and run:\n    pip install requests\n\nThen start the app again.",
    )
    sys.exit(1)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")
CACHE_PATH = os.path.join(APP_DIR, "price_cache_v2.json")
CACHE_TTL = 6 * 3600  # cached prices are reused for 6 hours
UA = {"User-Agent": "Mozilla/5.0 (SteamMarketHelper)"}
PRICE_DELAY = 3.2  # Steam allows ~20 price lookups per minute
LIST_DELAY = 5     # seconds between listings

# (display name, app id, context id)
GAMES = [
    ("Counter-Strike 2", 730, 2),
    ("Dota 2", 570, 2),
    ("Team Fortress 2", 440, 2),
    ("Rust", 252490, 2),
    ("PUBG: Battlegrounds", 578080, 2),
    ("Unturned", 304930, 2),
    ("Don't Starve Together", 322330, 2),
    ("Golf It!", 571740, 2),
    ("Steam items (cards, gems, backgrounds)", 753, 6),
]
GAME_NAMES = {a: n for n, a, _ in GAMES}
CURRENCIES = {  # only currencies that use 2 decimal places
    "USD ($)": 1, "GBP (£)": 2, "EUR (€)": 3, "CHF": 4,
    "CAD (C$)": 20, "AUD (A$)": 21, "NZD (NZ$)": 22,
}


def game_name(app):
    return GAME_NAMES.get(app, f"App {app}")


# ----------------------------------------------------------------- helpers
class Stop(Exception):
    pass


class Ctl:
    """Lets background work log, wait, and be cancelled."""

    def __init__(self, log):
        self.log = log
        self.stop = threading.Event()

    def check(self):
        if self.stop.is_set():
            raise Stop()

    def sleep(self, secs):
        end = time.time() + secs
        while time.time() < end:
            self.check()
            time.sleep(0.25)


def clean_cookie(value, name):
    v = value.strip().strip(";").strip('"').strip("'")
    if v.lower().startswith(name.lower() + "="):
        v = v[len(name) + 1:]
    return v.replace("||", "%7C%7C")


def resolve_steamid(text):
    """Accept a SteamID64, a profile URL, or a custom-URL name."""
    t = text.strip()
    if re.fullmatch(r"7656\d{13}", t):
        return t
    m = re.search(r"/profiles/(7656\d{13})", t)
    if m:
        return m.group(1)
    m = re.search(r"/id/([^/?#]+)", t)
    vanity = m.group(1) if m else t
    if not re.fullmatch(r"[A-Za-z0-9_\-]{2,64}", vanity):
        raise ValueError("That doesn't look like a SteamID64 or a Steam profile link.")
    r = requests.get(f"https://steamcommunity.com/id/{vanity}/?xml=1",
                     headers=UA, timeout=20)
    m = re.search(r"<steamID64>(\d+)</steamID64>", r.text)
    if not m:
        raise ValueError(f"Couldn't find a Steam profile named '{vanity}'.")
    return m.group(1)


def profile_name(steamid):
    r = requests.get(f"https://steamcommunity.com/profiles/{steamid}/?xml=1",
                     headers=UA, timeout=20)
    m = re.search(r"<steamID><!\[CDATA\[(.*?)\]\]></steamID>", r.text, re.S)
    return m.group(1) if m else None


def discover_inventories(steamid, cookies=None):
    """Read Steam's inventory page and return [(game name, appid, contextid, item count)]."""
    r = requests.get(f"https://steamcommunity.com/profiles/{steamid}/inventory/",
                     headers=UA, cookies=cookies, timeout=30)
    marker = "g_rgAppContextData = "
    i = r.text.find(marker)
    if i == -1:
        raise ValueError("Steam didn't return an inventory list. The inventory may be private "
                         "(see README), or Steam changed its page - add games by hand instead.")
    try:
        data, _ = json.JSONDecoder().raw_decode(r.text[i + len(marker):])
    except ValueError:
        raise ValueError("Couldn't read Steam's inventory list - add games by hand instead.")
    if not isinstance(data, dict):
        data = {}
    out = []
    for key, app in data.items():
        try:
            appid = int(app.get("appid", key))
        except (ValueError, TypeError, AttributeError):
            continue
        name = html.unescape(str(app.get("name") or f"App {appid}"))
        for cid, ctx in (app.get("rgContexts") or {}).items():
            try:
                count = int(ctx.get("asset_count", 0))
                cid = int(cid)
            except (ValueError, TypeError, AttributeError):
                continue
            if count <= 0:
                continue
            if appid == 753 and cid != 6:  # only the Community context is sellable
                continue
            out.append((name, appid, cid, count))
    out.sort(key=lambda x: -x[3])
    return out


def parse_price(text):
    if not text:
        return None
    c = re.sub(r"[^\d.,]", "", text)
    c = c.replace(",", ".") if ("," in c and "." not in c) else c.replace(",", "")
    try:
        return float(c)
    except ValueError:
        return None


def fees(seller_cents, publisher_pct):
    return max(1, seller_cents * 5 // 100) + max(1, seller_cents * publisher_pct // 100)


def seller_receives(buyer_cents, publisher_pct):
    """Largest seller amount whose buyer price (seller + fees) <= buyer_cents."""
    for s in range(buyer_cents, 0, -1):
        if s + fees(s, publisher_pct) <= buyer_cents:
            return s
    return 0


def build_rows(assets, prices, p):
    """Turn scanned assets + prices into the rows to show/sell, applying every limit."""
    listed = p.get("listed", {})
    owned, used = {}, {}
    for a in assets:
        k = (a["app"], a["name"])
        owned[k] = owned.get(k, 0) + a["amount"]
        used[k] = used.get(k, 0) + listed.get(f"{a['app']}:{a['assetid']}", 0)
    left, rows = {}, []
    stats = {"limited": 0, "too_few": 0}
    for a in assets:
        amount = a["amount"] - listed.get(f"{a['app']}:{a['assetid']}", 0)
        if amount <= 0:
            continue  # already submitted for listing this session
        price = prices.get(f"{a['app']}:{p['currency']}:{a['name']}")
        if price is None:
            continue
        cents = round(price * 100)
        if not (p["lo"] <= cents <= p["hi"]):
            continue
        buyer = cents - p["under"]
        if buyer < 3:  # Steam's minimum
            continue
        k = (a["app"], a["name"])
        if owned[k] < p["min_copies"]:
            stats["too_few"] += amount
            continue
        if p["max_copies"]:
            remaining = left.setdefault(k, max(0, p["max_copies"] - used[k]))
            take = min(amount, remaining)
            left[k] = remaining - take
            stats["limited"] += amount - take
            if take <= 0:
                continue
            amount = take
        rows.append(dict(a, amount=amount, owned=owned[k], buyer=buyer,
                         receive=seller_receives(buyer, p["pub"])))
    rows.sort(key=lambda r: (-r["buyer"], r["name"]))
    return rows, stats


def log_stats(log, stats):
    if stats["limited"]:
        log(f"Copy limit: {stats['limited']} extra cop{'y' if stats['limited']==1 else 'ies'} "
            "left out of the results.")
    if stats["too_few"]:
        log(f"{stats['too_few']} item(s) skipped because you own fewer copies than your minimum.")


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


# ------------------------------------------------------------ Steam access
def fetch_assets(steamid, app, ctx, cookies, ctl):
    name = game_name(app)
    url = f"https://steamcommunity.com/inventory/{steamid}/{app}/{ctx}"
    params = {"l": "english", "count": 500}
    headers = dict(UA, Referer=f"https://steamcommunity.com/profiles/{steamid}/inventory/")
    descs, assets = {}, []
    held = unmarketable = total_seen = 0
    wait, tries, err_tries = 30, 0, 0
    while True:
        ctl.check()
        try:
            r = requests.get(url, params=params, headers=headers,
                             cookies=cookies, timeout=30)
        except requests.RequestException as e:
            ctl.log(f"  {name}: network error ({e}) - skipping this game.")
            return assets
        if r.status_code == 403:
            ctl.log(f"  {name}: inventory is private or blocked - skipping. "
                    "(Set Inventory to Public in your Steam privacy settings.)")
            return []
        if r.status_code == 429:
            tries += 1
            if tries > 6:
                ctl.log(f"  {name}: still rate limited - skipping. Try again later.")
                return assets
            ctl.log(f"  {name}: rate limited, waiting {wait}s ({tries}/6)...")
            ctl.sleep(wait)
            wait = min(wait * 2, 300)
            continue
        if r.status_code != 200:
            err_tries += 1
            if err_tries > 2:
                ctl.log(f"  {name}: HTTP {r.status_code} from Steam - skipping. "
                        f"(Context id {ctx} may be wrong for this game, or Steam is "
                        "having trouble.)")
                return assets
            ctl.log(f"  {name}: HTTP {r.status_code}, retrying in 10s ({err_tries}/2)...")
            ctl.sleep(10)
            continue
        tries = err_tries = 0
        try:
            data = r.json()
        except ValueError:
            ctl.log(f"  {name}: unreadable reply - skipping.")
            return assets
        if not data or "assets" not in data:
            break
        for d in data.get("descriptions", []):
            descs[(d["classid"], d["instanceid"])] = d
        for a in data["assets"]:
            total_seen += 1
            d = descs.get((a["classid"], a["instanceid"]))
            if not d or d.get("marketable") != 1:
                unmarketable += 1
            elif d.get("tradable") != 1:
                held += 1
            else:
                assets.append({"app": app, "ctx": ctx, "assetid": a["assetid"],
                               "amount": int(a.get("amount", 1)),
                               "name": d["market_hash_name"]})
        if data.get("more_items"):
            params["start_assetid"] = data["last_assetid"]
            ctl.sleep(3)
        else:
            break
    ctl.log(f"  {name}: {total_seen} items - {len(assets)} sellable, "
            f"{unmarketable} not marketable, {held} on hold.")
    if total_seen == 0:
        ctl.log(f"  {name}: no items found. Check that your Steam ID is right, your "
                f"inventory is Public, and the context id ({ctx}) is correct.")
    return assets


def get_price(app, name, currency, cookies, ctl):
    url = "https://steamcommunity.com/market/priceoverview/"
    params = {"appid": app, "currency": currency, "market_hash_name": name}
    wait = 60
    for attempt in range(1, 8):
        ctl.check()
        try:
            r = requests.get(url, params=params, headers=UA, cookies=cookies, timeout=30)
        except requests.RequestException as e:
            ctl.log(f"  network error ({e}), retrying in 10s...")
            ctl.sleep(10)
            continue
        if r.status_code == 200:
            try:
                j = r.json()
            except ValueError:
                j = {}
            if j.get("success"):
                return parse_price(j.get("lowest_price") or j.get("median_price"))
        ctl.log(f"  price lookup HTTP {r.status_code}, waiting {wait}s "
                f"({attempt}/7)... (Steam is throttling - this is normal)")
        ctl.sleep(wait)
        wait = min(wait + 60, 300)
    return None


def sell_item(steamid, row, receive_cents, cookies):
    url = "https://steamcommunity.com/market/sellitem/"
    headers = dict(UA, Referer=f"https://steamcommunity.com/profiles/{steamid}/inventory",
                   Origin="https://steamcommunity.com")
    data = {"sessionid": cookies["sessionid"], "appid": row["app"],
            "contextid": row["ctx"], "assetid": row["assetid"],
            "amount": row["amount"], "price": receive_cents}
    return requests.post(url, data=data, headers=headers, cookies=cookies, timeout=30)


# --------------------------------------------------------------------- GUI
class App:
    def __init__(self, root):
        self.root = root
        root.title("Steam Market Helper")
        h = min(900, root.winfo_screenheight() - 80)
        root.geometry(f"1060x{h}")
        root.minsize(940, min(720, h))
        self.q = queue.Queue()
        self.ctl = None
        self.busy = False
        self.rows = {}
        self.steamid = None
        self.scan_data = None   # (assets, prices, currency) from the last scan
        self.listed = {}        # 'app:assetid' -> amount submitted this session
        self.settings = load_json(SETTINGS_PATH, {})
        self.build_ui()
        self.apply_settings()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self.pump)

    # ---- layout
    def build_ui(self):
        pad = {"padx": 8, "pady": 4}
        outer = ttk.Frame(self.root, padding=8)
        outer.pack(fill="both", expand=True)

        # 1. details
        f1 = ttk.LabelFrame(outer, text=" 1. Your Steam details ")
        f1.pack(fill="x", **pad)
        f1.columnconfigure(1, weight=1)
        ttk.Label(f1, text="Steam ID or profile link:").grid(row=0, column=0, sticky="w", **pad)
        self.steamid_var = tk.StringVar()
        ttk.Entry(f1, textvariable=self.steamid_var).grid(row=0, column=1, sticky="ew", **pad)
        bf = ttk.Frame(f1)
        bf.grid(row=0, column=2, **pad)
        ttk.Button(bf, text="Verify", command=self.verify_id).pack(side="left")
        ttk.Button(bf, text="Open profile", command=self.open_profile).pack(side="left", padx=(6, 0))
        self.verify_var = tk.StringVar(value="Tip: click Verify to confirm this is YOUR account.")
        ttk.Label(f1, textvariable=self.verify_var, foreground="#555").grid(
            row=1, column=0, columnspan=3, sticky="w", padx=8)

        ttk.Label(f1, text="steamLoginSecure cookie:").grid(row=2, column=0, sticky="w", **pad)
        self.login_var = tk.StringVar()
        self.login_entry = ttk.Entry(f1, textvariable=self.login_var, show="•")
        self.login_entry.grid(row=2, column=1, columnspan=2, sticky="ew", **pad)
        ttk.Label(f1, text="sessionid cookie:").grid(row=3, column=0, sticky="w", **pad)
        self.sess_var = tk.StringVar()
        self.sess_entry = ttk.Entry(f1, textvariable=self.sess_var, show="•")
        self.sess_entry.grid(row=3, column=1, columnspan=2, sticky="ew", **pad)
        self.show_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(f1, text="Show cookies", variable=self.show_var,
                        command=self.toggle_show).grid(row=4, column=1, sticky="w", padx=8)
        ttk.Label(
            f1, foreground="#555", wraplength=900, justify="left",
            text="Cookies are only needed to LIST items (they also help avoid rate limits "
                 "when scanning). They stay in memory and are never saved. Treat them like "
                 "a password - never share them. See README for how to get them.",
        ).grid(row=5, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 6))

        # 2 + 3 side by side
        mid = ttk.Frame(outer)
        mid.pack(fill="x")
        mid.columnconfigure(0, weight=2)
        mid.columnconfigure(1, weight=3)

        f2 = ttk.LabelFrame(mid, text=" 2. Games to check ")
        f2.grid(row=0, column=0, sticky="nsew", **pad)
        self.game_vars = {}
        for i, (n, a, c) in enumerate(GAMES):
            v = tk.BooleanVar(value=(a == 730))
            self.game_vars[(a, c)] = v
            ttk.Checkbutton(f2, text=n, variable=v).grid(
                row=i // 2, column=i % 2, sticky="w", padx=8, pady=1)
        rr = (len(GAMES) + 1) // 2
        self.find_btn = ttk.Button(f2, text="🔍  Find my games automatically…",
                                   command=self.find_inventories)
        self.find_btn.grid(row=rr, column=0, columnspan=2, sticky="w", padx=8, pady=(6, 0))
        ttk.Label(f2, text="Other games (appid:context, comma separated):").grid(
            row=rr + 1, column=0, columnspan=2, sticky="w", padx=8, pady=(6, 0))
        self.custom_var = tk.StringVar()
        ttk.Entry(f2, textvariable=self.custom_var).grid(
            row=rr + 2, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 6))

        f3 = ttk.LabelFrame(mid, text=" 3. Safety limits & options ")
        f3.grid(row=0, column=1, sticky="nsew", **pad)
        self.min_var = tk.StringVar(value="0.04")
        self.max_var = tk.StringVar(value="1.00")
        self.under_var = tk.StringVar(value="0")
        self.pub_var = tk.StringVar(value="10")
        self.cur_var = tk.StringVar(value="USD ($)")
        self.cache_var = tk.BooleanVar(value=True)
        self.minc_var = tk.StringVar(value="1")
        self.maxc_var = tk.StringVar(value="5")
        self.nolimit_var = tk.BooleanVar(value=True)
        g = dict(padx=6, pady=3)
        ttk.Label(f3, text="Lowest price:").grid(row=0, column=0, sticky="w", **g)
        ttk.Entry(f3, textvariable=self.min_var, width=8).grid(row=0, column=1, sticky="w", **g)
        ttk.Label(f3, text="Highest price:").grid(row=0, column=2, sticky="w", **g)
        ttk.Entry(f3, textvariable=self.max_var, width=8).grid(row=0, column=3, sticky="w", **g)
        ttk.Label(f3, foreground="#555", wraplength=400, justify="left",
                  text="Items priced outside this range are never shown or listed, so your "
                       "pricier items stay safe."
                  ).grid(row=1, column=0, columnspan=5, sticky="w", padx=6)
        ttk.Separator(f3).grid(row=2, column=0, columnspan=5, sticky="ew", pady=4)
        ttk.Label(f3, text="Only list items I own at least:").grid(
            row=3, column=0, columnspan=2, sticky="w", **g)
        ttk.Spinbox(f3, from_=1, to=9999, increment=1, width=6,
                    textvariable=self.minc_var).grid(row=3, column=2, sticky="w", **g)
        ttk.Label(f3, text="copies").grid(row=3, column=3, sticky="w", **g)
        ttk.Label(f3, text="List at most (per item):").grid(
            row=4, column=0, columnspan=2, sticky="w", **g)
        self.maxc_spin = ttk.Spinbox(f3, from_=5, to=9999, increment=5, width=6,
                                     textvariable=self.maxc_var)
        self.maxc_spin.grid(row=4, column=2, sticky="w", **g)
        ttk.Label(f3, text="copies").grid(row=4, column=3, sticky="w", **g)
        ttk.Checkbutton(f3, text="No limit", variable=self.nolimit_var,
                        command=self.toggle_limit).grid(row=4, column=4, sticky="w", **g)
        ttk.Separator(f3).grid(row=5, column=0, columnspan=5, sticky="ew", pady=4)
        ttk.Label(f3, text="Undercut (cents):").grid(row=6, column=0, sticky="w", **g)
        ttk.Entry(f3, textvariable=self.under_var, width=8).grid(row=6, column=1, sticky="w", **g)
        ttk.Label(f3, text="Publisher fee (%):").grid(row=6, column=2, sticky="w", **g)
        ttk.Entry(f3, textvariable=self.pub_var, width=8).grid(row=6, column=3, sticky="w", **g)
        ttk.Label(f3, text="Wallet currency:").grid(row=7, column=0, sticky="w", **g)
        ttk.Combobox(f3, textvariable=self.cur_var, values=list(CURRENCIES),
                     state="readonly", width=10).grid(row=7, column=1, columnspan=2, sticky="w", **g)
        ttk.Checkbutton(f3, text="Reuse prices from the last 6 hours",
                        variable=self.cache_var).grid(row=8, column=0, columnspan=5,
                                                      sticky="w", **g)

        # buttons
        bar = ttk.Frame(outer)
        bar.pack(fill="x", **pad)
        self.scan_btn = ttk.Button(bar, text="▶  Scan & price", command=self.start_scan)
        self.scan_btn.pack(side="left")
        self.stop_btn = ttk.Button(bar, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        ttk.Button(bar, text="Select all", command=self.select_all).pack(side="left", padx=(18, 0))
        ttk.Button(bar, text="Select none", command=self.select_none).pack(side="left", padx=6)
        self.apply_btn = ttk.Button(bar, text="↻ Re-apply limits", command=self.apply_filters)
        self.apply_btn.pack(side="left", padx=(18, 0))
        self.list_btn = ttk.Button(bar, text="List selected on Market…", command=self.list_selected)
        self.list_btn.pack(side="right")

        # results
        f4 = ttk.LabelFrame(outer, text=" 4. Results (select the items you want to sell) ")
        f4.pack(fill="both", expand=True, **pad)
        cols = ("game", "item", "qty", "own", "buyer", "receive", "status")
        self.tree = ttk.Treeview(f4, columns=cols, show="headings",
                                 selectmode="extended", height=8)
        heads = [("game", "Game", 140), ("item", "Item", 310), ("qty", "List", 45),
                 ("own", "Own", 45), ("buyer", "Buyer pays", 80),
                 ("receive", "You get ≈", 80), ("status", "Status", 200)]
        for c, t, w in heads:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c in ("game", "item", "status") else "e")
        sb = ttk.Scrollbar(f4, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.update_summary)
        self.summary_var = tk.StringVar(value="No results yet.")
        ttk.Label(outer, textvariable=self.summary_var).pack(anchor="w", padx=10)

        # log
        f5 = ttk.LabelFrame(outer, text=" Activity log ")
        f5.pack(fill="both", expand=False, **pad)
        self.log_text = tk.Text(f5, height=6, state="disabled", wrap="word")
        lsb = ttk.Scrollbar(f5, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=lsb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        lsb.pack(side="right", fill="y")

    # ---- settings
    def apply_settings(self):
        s = self.settings
        self.steamid_var.set(s.get("steamid", ""))
        for k, var in (("min", self.min_var), ("max", self.max_var),
                       ("undercut", self.under_var), ("pub", self.pub_var),
                       ("custom", self.custom_var)):
            if k in s:
                var.set(s[k])
        for k, var in (("minc", self.minc_var), ("maxc", self.maxc_var)):
            if k in s:
                var.set(s[k])
        if "nolimit" in s:
            self.nolimit_var.set(s["nolimit"])
        self.toggle_limit()
        if s.get("currency") in CURRENCIES:
            self.cur_var.set(s["currency"])
        if "games" in s:
            chosen = {tuple(g) for g in s["games"]}
            for key, v in self.game_vars.items():
                v.set(key in chosen)

    def save_settings(self):
        save_json(SETTINGS_PATH, {  # cookies are deliberately NOT saved
            "steamid": self.steamid_var.get().strip(),
            "min": self.min_var.get(), "max": self.max_var.get(),
            "undercut": self.under_var.get(), "pub": self.pub_var.get(),
            "currency": self.cur_var.get(), "custom": self.custom_var.get(),
            "minc": self.minc_var.get(), "maxc": self.maxc_var.get(),
            "nolimit": self.nolimit_var.get(),
            "games": [list(k) for k, v in self.game_vars.items() if v.get()],
        })

    def toggle_limit(self):
        self.maxc_spin.configure(state="disabled" if self.nolimit_var.get() else "normal")

    def toggle_show(self):
        ch = "" if self.show_var.get() else "•"
        self.login_entry.configure(show=ch)
        self.sess_entry.configure(show=ch)

    # ---- logging / queue
    def log(self, msg):
        self.q.put(("log", msg))

    def pump(self):
        try:
            while True:
                kind, *args = self.q.get_nowait()
                if kind == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", args[0] + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "rows":
                    self.show_rows(args[0])
                elif kind == "status":
                    if self.tree.exists(args[0]):
                        self.tree.set(args[0], "status", args[1])
                elif kind == "busy":
                    self.set_busy(args[0])
                elif kind == "steamid":
                    self.steamid = args[0]
                    self.steamid_var.set(args[0])
                elif kind == "verify":
                    self.verify_var.set(args[0])
                elif kind == "inventories":
                    self.verify_var.set(f"Found {len(args[0])} inventories with items.")
                    self.show_inventory_picker(args[0])
                elif kind == "scan_data":
                    self.scan_data = (args[0], args[1], args[2])
                elif kind == "listed":
                    self.listed[args[0]] = self.listed.get(args[0], 0) + args[1]
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def set_busy(self, busy):
        self.busy = busy
        self.scan_btn.configure(state="disabled" if busy else "normal")
        self.list_btn.configure(state="disabled" if busy else "normal")
        self.apply_btn.configure(state="disabled" if busy else "normal")
        self.find_btn.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if busy else "disabled")

    # ---- small actions
    def select_all(self):
        self.tree.selection_set(self.tree.get_children())

    def select_none(self):
        self.tree.selection_remove(self.tree.selection())

    def stop(self):
        if self.ctl:
            self.ctl.stop.set()
            self.log("Stopping...")

    def update_summary(self, *_):
        sel = self.tree.selection()
        b = r = 0
        for iid in sel:
            row = self.rows[iid]
            b += row["buyer"] * row["amount"]
            r += row["receive"] * row["amount"]
        self.summary_var.set(
            f"{len(sel)} selected of {len(self.rows)}  •  buyers pay {b/100:.2f}  •  "
            f"you receive about {r/100:.2f} after fees")

    def show_rows(self, rows):
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        for row in rows:
            iid = f"{row['app']}:{row['assetid']}"
            self.rows[iid] = row
            self.tree.insert("", "end", iid=iid, values=(
                game_name(row["app"]), row["name"], row["amount"], row["owned"],
                f"{row['buyer']/100:.2f}", f"{row['receive']/100:.2f}", ""))
        self.summary_var.set(f"{len(rows)} items in range. Select the ones you want to list.")

    # ---- verify id
    def verify_id(self):
        text = self.steamid_var.get()
        if not text.strip():
            messagebox.showinfo("Steam ID", "Enter your Steam ID or profile link first.")
            return
        self.verify_var.set("Checking...")

        def work():
            try:
                sid = resolve_steamid(text)
                name = profile_name(sid) or "(name hidden)"
                self.q.put(("steamid", sid))
                self.q.put(("verify", f"Found profile: {name}  ({sid}) - is that you? "
                                      "If not, use a different ID."))
            except Exception as e:
                self.q.put(("verify", f"Could not verify: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def find_inventories(self):
        text = self.steamid_var.get()
        if not text.strip():
            messagebox.showinfo("Steam ID", "Enter your Steam ID or profile link first.")
            return
        cookies = self.get_cookies() or None  # read widgets on the main thread
        self.verify_var.set("Looking up your inventories...")

        def work():
            try:
                sid = resolve_steamid(text)
                self.q.put(("steamid", sid))
                self.q.put(("inventories", discover_inventories(sid, cookies)))
            except Exception as e:
                self.q.put(("verify", f"Couldn't look up inventories: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def show_inventory_picker(self, invs):
        if not invs:
            messagebox.showinfo(
                "No inventories found",
                "Steam showed no inventories with items. Make sure your Steam ID is right and "
                "that Game details and Inventory are set to Public, then try again.")
            return
        win = tk.Toplevel(self.root)
        win.title("Your Steam inventories")
        win.geometry("580x460")
        win.transient(self.root)
        ttk.Label(win, justify="left",
                  text="Pick the inventories you want to scan, then click 'Use selected'.\n"
                       "Ctrl/Cmd-click or Shift-click to choose several.").pack(
            anchor="w", padx=10, pady=8)
        box = ttk.Frame(win)
        box.pack(fill="both", expand=True, padx=10)
        lb = tk.Listbox(box, selectmode="extended", activestyle="none")
        sb = ttk.Scrollbar(box, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for name, app, ctx, count in invs:
            lb.insert("end", f"{name}  -  {count:,} items   [{app}:{ctx}]")
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=10, pady=8)
        ttk.Button(bar, text="Select all", command=lambda: lb.selection_set(0, "end")).pack(side="left")

        def use():
            chosen = [invs[i] for i in lb.curselection()]
            if not chosen:
                messagebox.showinfo("Nothing selected", "Select at least one inventory.", parent=win)
                return
            self.apply_inventories(chosen)
            win.destroy()
        ttk.Button(bar, text="Use selected", command=use).pack(side="right")
        ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right", padx=6)

    def apply_inventories(self, chosen):
        picked = {(a, c) for _, a, c, _ in chosen}
        for n, a, c, _ in chosen:
            GAME_NAMES.setdefault(a, n)
        for key, var in self.game_vars.items():
            var.set(key in picked)
        extra = [f"{a}:{c}" for _, a, c, _ in chosen if (a, c) not in self.game_vars]
        self.custom_var.set(", ".join(extra))
        self.log(f"Selected {len(chosen)} inventor{'y' if len(chosen) == 1 else 'ies'} to scan.")

    def open_profile(self):
        try:
            sid = resolve_steamid(self.steamid_var.get())
        except Exception as e:
            messagebox.showerror("Steam ID", str(e))
            return
        webbrowser.open(f"https://steamcommunity.com/profiles/{sid}")

    # ---- input gathering
    def get_cookies(self):
        c = {}
        login = clean_cookie(self.login_var.get(), "steamLoginSecure")
        sess = clean_cookie(self.sess_var.get(), "sessionid")
        if login:
            c["steamLoginSecure"] = login
        if sess:
            c["sessionid"] = sess
        return c

    def get_params(self):
        try:
            lo = round(float(self.min_var.get()) * 100)
            hi = round(float(self.max_var.get()) * 100)
            under = int(self.under_var.get())
            pub = int(self.pub_var.get())
        except ValueError:
            messagebox.showerror("Check your numbers",
                                 "Price range, undercut and fee must be numbers.")
            return None
        if lo > hi:
            messagebox.showerror("Check your numbers",
                                 "Lowest price is higher than highest price.")
            return None
        try:
            min_copies = int(self.minc_var.get())
        except ValueError:
            messagebox.showerror("Check your numbers", "Minimum copies must be a whole number.")
            return None
        if min_copies < 1:
            messagebox.showerror("Check your numbers", "Minimum copies must be at least 1.")
            return None
        max_copies = None
        if not self.nolimit_var.get():
            try:
                max_copies = int(self.maxc_var.get())
            except ValueError:
                max_copies = 0
            if max_copies < 5 or max_copies % 5:
                messagebox.showerror("Check your numbers",
                                     "'List at most' must be a multiple of 5 (5, 10, 15...). "
                                     "Tick 'No limit' to list every copy.")
                return None
            if max_copies < min_copies:
                messagebox.showerror("Check your numbers",
                                     "'List at most' is lower than 'Only list items I own at "
                                     "least', so nothing could ever be listed.")
                return None
        games = [k for k, v in self.game_vars.items() if v.get()]
        for part in self.custom_var.get().split(","):
            part = part.strip()
            if not part:
                continue
            m = re.fullmatch(r"(\d+)\s*:\s*(\d+)", part)
            if not m:
                messagebox.showerror("Other games", f"'{part}' should look like 730:2")
                return None
            games.append((int(m.group(1)), int(m.group(2))))
        if not games:
            messagebox.showerror("Games", "Select at least one game.")
            return None
        if not self.steamid_var.get().strip():
            messagebox.showerror("Steam ID", "Enter your Steam ID or profile link.")
            return None
        return {"steamid": self.steamid_var.get(), "lo": lo, "hi": hi, "under": under,
                "pub": pub, "min_copies": min_copies, "max_copies": max_copies,
                "listed": dict(self.listed), "games": list(dict.fromkeys(games)),
                "currency": CURRENCIES[self.cur_var.get()],
                "use_cache": self.cache_var.get(), "cookies": self.get_cookies()}

    # ---- scan
    def start_scan(self):
        p = self.get_params()
        if not p:
            return
        self.save_settings()
        self.ctl = Ctl(self.log)
        self.set_busy(True)
        threading.Thread(target=self.scan_worker, args=(p, self.ctl), daemon=True).start()

    def scan_worker(self, p, ctl):
        try:
            steamid = resolve_steamid(p["steamid"])
            self.q.put(("steamid", steamid))
            cookies = p["cookies"] or None
            if not cookies:
                ctl.log("Tip: adding cookies reduces rate limiting, but isn't required to scan.")
            assets = []
            for app, ctx in p["games"]:
                ctl.check()
                ctl.log(f"Fetching inventory: {game_name(app)}...")
                assets += fetch_assets(steamid, app, ctx, cookies, ctl)
            if not assets:
                ctl.log("Nothing sellable found.")
                return
            cache = load_json(CACHE_PATH, {})
            unique = sorted({(a["app"], a["name"]) for a in assets})
            ctl.log(f"Pricing {len(unique)} unique items (about {len(unique)*PRICE_DELAY/60:.1f} "
                    "min if none are cached)...")
            prices = {}
            for i, (app, name) in enumerate(unique, 1):
                ctl.check()
                key = f"{app}:{p['currency']}:{name}"
                ent = cache.get(key)
                if p["use_cache"] and ent and time.time() - ent[1] < CACHE_TTL:
                    prices[key] = ent[0]
                    continue
                price = get_price(app, name, p["currency"], cookies, ctl)
                ctl.sleep(PRICE_DELAY)
                ctl.log(f"[{i}/{len(unique)}] {name}: "
                        f"{'%.2f' % price if price is not None else 'no price'}")
                if price is not None:
                    prices[key] = price
                    cache[key] = [price, time.time()]
                    save_json(CACHE_PATH, cache)
            self.q.put(("scan_data", assets, prices, p["currency"]))
            rows, stats = build_rows(assets, prices, p)
            self.q.put(("rows", rows))
            ctl.log(f"Done. {len(rows)} listing(s) are in your price range and limits.")
            log_stats(ctl.log, stats)
        except Stop:
            ctl.log("Stopped.")
        except Exception as e:
            ctl.log(f"Error: {e}")
        finally:
            self.q.put(("busy", False))

    def apply_filters(self):
        if not self.scan_data:
            messagebox.showinfo("Scan first",
                                "Run Scan & price first. After that you can change the price "
                                "range or copy limits and press Re-apply limits without "
                                "scanning again.")
            return
        p = self.get_params()
        if not p:
            return
        assets, prices, cur = self.scan_data
        if p["currency"] != cur:
            messagebox.showinfo("Currency changed",
                                "You changed the wallet currency since the scan. Run Scan & "
                                "price again to get prices in the new currency.")
            return
        self.save_settings()
        rows, stats = build_rows(assets, prices, p)
        self.show_rows(rows)
        self.log(f"Limits re-applied: {len(rows)} listing(s) match.")
        log_stats(self.log, stats)

    # ---- list
    def list_selected(self):
        sel = [i for i in self.tree.selection()
               if not self.tree.set(i, "status").startswith("Listed")]
        if not sel:
            messagebox.showinfo("Nothing to list", "Select some items that haven't been listed yet.")
            return
        cookies = self.get_cookies()
        if "steamLoginSecure" not in cookies or "sessionid" not in cookies:
            messagebox.showerror("Cookies needed",
                                 "Listing needs both the steamLoginSecure and sessionid cookies. "
                                 "See the README for how to get them.")
            return
        if not self.steamid:
            messagebox.showerror("Steam ID", "Run a scan first so your Steam ID is confirmed.")
            return
        b = sum(self.rows[i]["buyer"] * self.rows[i]["amount"] for i in sel)
        r = sum(self.rows[i]["receive"] * self.rows[i]["amount"] for i in sel)
        cur = self.cur_var.get()
        if not messagebox.askyesno(
                "Confirm listing",
                f"List {len(sel)} item(s) on the Steam Community Market?\n\n"
                f"Buyers will pay about {b/100:.2f} total.\n"
                f"You will receive about {r/100:.2f} after fees (as Steam Wallet funds).\n"
                f"Wallet currency must be: {cur}\n\n"
                "You must then approve each listing in the Steam Mobile app."):
            return
        self.ctl = Ctl(self.log)
        self.set_busy(True)
        threading.Thread(target=self.list_worker,
                         args=(sel, cookies, self.steamid, self.ctl), daemon=True).start()

    def list_worker(self, iids, cookies, steamid, ctl):
        listed = 0
        try:
            for iid in iids:
                ctl.check()
                row = self.rows[iid]
                try:
                    r = sell_item(steamid, row, row["receive"], cookies)
                except requests.RequestException as e:
                    self.q.put(("status", iid, f"FAILED: network error"))
                    ctl.log(f"Network error listing {row['name']}: {e}")
                    continue
                if r.status_code == 429:
                    ctl.log("Steam is rate limiting listings - stopping. Wait a while and retry.")
                    break
                try:
                    j = r.json()
                except ValueError:
                    self.q.put(("status", iid, f"FAILED: HTTP {r.status_code}"))
                    ctl.log(f"FAILED {row['name']}: HTTP {r.status_code}")
                    if r.status_code in (401, 403):
                        ctl.log("Your cookies look invalid or expired - stopping.")
                        break
                    continue
                if j.get("success"):
                    listed += 1
                    need = j.get("needs_mobile_confirmation") or j.get("needs_email_confirmation")
                    self.q.put(("listed", f"{row['app']}:{row['assetid']}", row["amount"]))
                    self.q.put(("status", iid, "Listed - confirm in app" if need else "Listed"))
                    ctl.log(f"Listed {row['name']} (buyer pays {row['buyer']/100:.2f})")
                else:
                    msg = str(j.get("message", j))
                    self.q.put(("status", iid, f"FAILED: {msg[:60]}"))
                    ctl.log(f"FAILED {row['name']}: {msg}")
                    if "logged in" in msg.lower():
                        ctl.log("Your cookies look invalid or expired - stopping.")
                        break
                ctl.sleep(LIST_DELAY)
            ctl.log(f"Finished. {listed} listing(s) submitted. Open the Steam Mobile app > "
                    "Confirmations and approve them, or they will not go live.")
        except Stop:
            ctl.log(f"Stopped. {listed} listing(s) were submitted before stopping.")
        except Exception as e:
            ctl.log(f"Error: {e}")
        finally:
            self.q.put(("busy", False))

    def on_close(self):
        if self.busy and not messagebox.askyesno("Quit", "Work is still running. Quit anyway?"):
            return
        if self.ctl:
            self.ctl.stop.set()
        self.save_settings()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

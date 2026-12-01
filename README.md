# Steam Market Helper

A small desktop app that scans your Steam inventories, shows every item worth a price
range you choose (default **$0.04 – $1.00**), and lets you list the ones you pick on the
Steam Community Market.

Works with CS2, Dota 2, Team Fortress 2, Rust, PUBG, Unturned, Don't Starve Together,
Golf It!, and Steam items (trading cards, gems, backgrounds) out of the box, and you can add
any other game.

> **Not affiliated with Valve or Steam.** Automating account actions is at your own risk.
> The app never lists anything until you select items and confirm, and every listing still
> has to be approved in the Steam Mobile app.

---

## Contents

1. [What you need](#1-what-you-need)
2. [Install and start the app](#2-install-and-start-the-app)
3. [Make your inventory public](#3-make-your-inventory-public)
4. [Find your Steam ID](#4-find-your-steam-id)
5. [Get your cookies (steamLoginSecure and sessionid)](#5-get-your-cookies)
6. [Use the app, step by step](#6-use-the-app-step-by-step)
7. [Approve listings in the Steam Mobile app](#7-approve-listings-in-the-steam-mobile-app)
8. [Fees: what you actually receive](#8-fees-what-you-actually-receive)
9. [Keeping your account safe](#9-keeping-your-account-safe)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. What you need

- **Python 3.9 or newer.** Download it from <https://www.python.org/downloads/>.
  - **Windows:** during install, tick **"Add python.exe to PATH"** on the first screen.
  - **macOS:** use the installer from python.org (it includes the window toolkit the app needs).
  - **Linux:** you may also need `sudo apt install python3-tk`.
- A Steam account that can use the Community Market. Steam requires the **Steam Guard Mobile
  Authenticator** to be enabled, and the account must not be limited (it must have spent at
  least $5).
- Your **Steam ID**, plus two **cookies** if you want to list items. Sections 4 and 5 explain
  both. You can scan and price items without cookies.

## 2. Install and start the app

1. Unzip the folder somewhere you can find it (for example, your Documents folder).
2. Start the app:
   - **Windows:** double-click **`run_windows.bat`**.
   - **macOS:** double-click **`run_mac_linux.command`**. If macOS refuses to open it, right-click
     the file, choose **Open**, then **Open** again. If it still won't run, open Terminal,
     type `chmod +x ` (with a trailing space), drag the file into the Terminal window, press
     Enter, then try again.
   - **Linux:** open a terminal in the folder and run `bash run_mac_linux.command`.
3. The first launch installs a small helper package (`requests`) automatically. A window
   titled **Steam Market Helper** then opens.

Prefer the command line? Run `pip install requests` once, then `python steam_market_helper.py`
(`python3` on macOS/Linux).

## 3. Make your inventory public

Steam only shows your inventory to the app if it's public.

1. Open <https://steamcommunity.com/my/edit/settings> while logged in (or go to your profile,
   click **Edit Profile**, then **Privacy Settings**).
2. Set **Game details** to **Public**.
3. Set **Inventory** to **Public**.
4. Wait a minute for the change to take effect.

You can set it back to Friends Only or Private after you're done.

## 4. Find your Steam ID

Your Steam ID (also called **SteamID64**) is a 17-digit number starting with `7656119`.

**Easiest: let the app figure it out.**
1. Open <https://steamcommunity.com> and log in.
2. Click your name at the top, then **Profile**.
3. Copy the full link from your browser's address bar. It looks like one of these:
   - `https://steamcommunity.com/profiles/76561198012345678/`
   - `https://steamcommunity.com/id/yourcustomname/`
4. Paste that link into the **Steam ID or profile link** box in the app.
5. Click **Verify**. The app shows the **name of the profile it found**. Make sure it is
   *your* profile.

If your link already has a long number in it (the first example), that number is your Steam ID.

**Be careful with third-party lookup sites.** Some sites, such as steamid.io, can match a
similar name and return a **different person's** ID, and lookups with the wrong capitalization
or a common name can land on another account. If the ID is wrong, the app will find
"0 items" or someone else's items. Always click **Verify** (and **Open profile** if unsure)
to confirm the name matches your account before scanning.

## 5. Get your cookies

> You only need these to **list** items for sale. They're like a temporary password for your
> Steam account, so **never share them, post them, or take screenshots of them.** The app
> keeps them in memory only and never saves them to disk.

You need two values from your browser: **`steamLoginSecure`** and **`sessionid`**.

### Google Chrome, Microsoft Edge, Brave, Opera

1. Go to <https://steamcommunity.com> and make sure you are **logged in** (your name appears
   in the top right).
2. Press **F12** (Mac: **Cmd + Option + I**) to open developer tools.
3. Click the **Application** tab. If you don't see it, click the **»** arrow at the right
   end of the tab row and pick **Application**.
4. In the left sidebar, expand **Storage → Cookies** and click **`https://steamcommunity.com`**.
5. In the table, click the row named **`steamLoginSecure`**. Copy its **Value**: double-click
   the value cell and press Ctrl+C (Cmd+C on Mac), or click the row and copy from the
   **Cookie Value** box at the bottom of the panel. It's very long, and it's normal for it
   to contain `%7C%7C`.
6. Do the same for the row named **`sessionid`** (a shorter value).
7. Paste each into the matching box in the app.

### Firefox

1. Log in at <https://steamcommunity.com> and press **F12**.
2. Click the **Storage** tab (use the **»** arrow if it's hidden).
3. Expand **Cookies → https://steamcommunity.com**.
4. Find **`steamLoginSecure`** and **`sessionid`**, and copy each **Value**.

### Safari (Mac)

1. Turn on developer tools: **Safari → Settings → Advanced → "Show features for web developers"**.
2. Log in at <https://steamcommunity.com>, then choose **Develop → Show Web Inspector**.
3. Open the **Storage** tab, then **Cookies → steamcommunity.com**.
4. Copy the **Value** of **`steamLoginSecure`** and **`sessionid`**.

### Can't see `steamLoginSecure`?

- Make sure you're looking at cookies for **`steamcommunity.com`**, not `store.steampowered.com`.
- Make sure you're **logged in on steamcommunity.com**. Open <https://steamcommunity.com/market/>
  and check your name shows at the top, then click the refresh icon in the cookie panel.
- `sessionid` alone is **not enough**. You need both cookies to list items.
- Use a normal browser window (not the Steam desktop app) and not a private/incognito window
  you opened without logging in.

### When cookies stop working

They stop working when you log out of Steam in that browser or they expire. Just copy fresh
values and paste them in again.

## 6. Use the app, step by step

1. **Enter your Steam ID** (or profile link) and click **Verify**. Confirm the name is yours.
2. **Paste your cookies** if you plan to list items. Tick **Show cookies** if you want to
   double-check what you pasted.
3. **Pick your games.** Two ways:
   - **Easiest:** click **🔍 Find my games automatically…**. The app reads your Steam inventory
     page and shows every game you have items in, with the number of items. Select the ones
     you want (Ctrl/Cmd-click or Shift-click for several) and click **Use selected**. Your
     inventory must be **Public** for this to work.
   - **By hand:** tick the common games in the list, or type `appid:context` pairs in
     **Other games** (comma separated), for example `730:2, 252490:2`. See
     [Finding an app ID and context ID by hand](#finding-an-app-id-and-context-id-by-hand).
4. **Set your safety limits.**
   - **Lowest price / Highest price** (default $0.04 to $1.00): items priced outside this range
     are never shown or listed, so your pricier items stay safe.
   - **Only list items I own at least _N_ copies of** (default 1): use this to hold back
     single copies. For example, set it to 2 to skip anything you only have one of.
   - **List at most _N_ copies (per item)**: untick **No limit** to cap how many copies of the
     same item get listed. It goes up in steps of 5 (5, 10, 15, ...). If you own 12 copies of an
     item and set the cap to 5, only 5 are listed and 7 stay in your inventory. Stacked items
     (like graffiti or cards) are trimmed to the cap too.
   - **Undercut (cents):** list this many cents *below* the current lowest listing to sell
     faster. `0` matches the lowest price.
   - **Wallet currency:** must match your Steam Wallet currency (you can see it at
     <https://store.steampowered.com/account>).
   - **Publisher fee:** 10% for almost all games; leave it unless you know otherwise.
5. Click **▶ Scan & price.** The app:
   - reads your inventories,
   - looks up the lowest market price of each unique item (Steam limits this to roughly 20
     per minute, so allow about 3 seconds per unique item. You can watch progress in the
     **Activity log**), and
   - fills the **Results** table with items inside your price range.
   You can press **Stop** at any time. Prices are remembered for 6 hours, so re-running is quick.
   - Changed your mind about a limit? Edit it and press **↻ Re-apply limits**. The table
     updates instantly without scanning again. (If you change the wallet currency, scan again.)
6. **Select the items you want to sell.** The **List** column is how many copies of that row
   will be listed, and **Own** is how many sellable copies you have in total. Click rows (Ctrl/Cmd-click or Shift-click for
   several) or press **Select all**. The line under the table shows what buyers will pay
   and what you will receive.
7. Click **List selected on Market…** and confirm. The app lists one item every ~5 seconds,
   and each row's **Status** column shows the result.
8. **Approve the listings in your Steam Mobile app** (next section).

> Tip: the first time, select just **one** cheap item and list it as a test. Then check the
> Steam Mobile app and <https://steamcommunity.com/market/> to see that it looks right.

### Finding an app ID and context ID by hand

Use this if **Find my games automatically** doesn't work for a game.

- **Context ID:** almost every game uses **`2`**. The exception is Steam's own items (trading
  cards, gems, backgrounds, emoticons), which use app **`753`** with context **`6`**.
- **App ID:** the number in a game's store link. For example,
  `https://store.steampowered.com/app/252490/Rust/` is app **252490**. You can also search for
  any game on <https://steamdb.info> and read the **App ID** at the top.
- **Straight from your inventory page:** open `https://steamcommunity.com/my/inventory/`, click
  the game's tab, and look at the end of the browser's address bar. It usually shows
  `#APPID_CONTEXT`, for example `#252490_2`, which means app `252490`, context `2`.
- **To test a pair,** open this in your browser (swap in your own numbers):
  `https://steamcommunity.com/inventory/YOUR_STEAMID64/APPID/CONTEXT?l=english&count=5`.
  If you see items, it's right. If you see `null` or an error, try a different context.

## 7. Approve listings in the Steam Mobile app

Steam requires you to confirm each listing:

1. Open the **Steam Mobile app** and go to the **Steam Guard / Confirmations** tab.
2. Tap each pending **Sell** confirmation and **Accept** it (or use "Accept all").
3. Your items then appear at <https://steamcommunity.com/market/> under **Your Listings**.

Listings you don't approve never go live. If your status shows an email confirmation
instead, check your email.

## 8. Fees: what you actually receive

Steam keeps roughly 15% of each sale (5% Steam fee + about 10% game fee), with a 1-cent
minimum for each. On cheap items that's a big share. For example:

| Buyer pays | You receive |
|-----------:|------------:|
| $0.04 | ~$0.02 |
| $0.08 | ~$0.06 |
| $0.24 | ~$0.21 |
| $1.00 | ~$0.88 |

Sale money goes into your **Steam Wallet** and can only be spent on Steam. It can't be
withdrawn as cash. The **You get ≈** column in the app is an estimate; Steam's own listing
screen is the final word.

## 9. Keeping your account safe

- Your cookies grant access to your account. **Don't send them to anyone**, including the
  person who gave you this app.
- The app **doesn't save cookies**. It does save your Steam ID, price range and chosen games
  in `settings.json`, and prices in `price_cache_v2.json`, both in the app's folder. Neither
  holds anything secret.
- When you're done, **log out of Steam in your browser** to end that session, which makes the
  cookies useless. If you ever pasted them somewhere you shouldn't have, log out and change
  your Steam password right away.
- Only download this app from someone you trust, and check the code if you can. It's one
  readable Python file (`steam_market_helper.py`) and only talks to `steamcommunity.com`.
- Listings can't be undone by the app. Remove or change them at
  <https://steamcommunity.com/market/> under **Your Listings**.

## 10. Troubleshooting

| What you see | What it means / what to do |
|---|---|
| **"0 items found" / "no items found"** | Wrong Steam ID (use **Verify**), inventory isn't Public, or the game's context ID is wrong. Open `https://steamcommunity.com/inventory/YOURID/APPID/2?l=english&count=5` in a browser to test. |
| **"Rate limited, waiting…"** | Normal. Steam throttles lookups. The app waits and retries by itself. If it keeps happening, stop and try again in 20–30 minutes (and turn off any VPN). Adding your cookies helps. |
| **"Couldn't look up inventories"** | Your inventory is probably private (see section 3), the Steam ID is wrong (use **Verify**), or Steam changed its page. Add the games by hand instead. |
| **"HTTP 500 … skipping this game"** | Steam errored or that game uses a different context ID. Try again later, or try context `1`, `3`, or `6` in **Other games**. |
| **Some items missing from the results** | They aren't marketable, are on a trade/market hold (usually up to 7 days), or are outside your price range. The log says how many were skipped. |
| **"FAILED: You must be logged in…"** | Your cookies are missing, wrong, or expired. Copy fresh values (section 5). |
| **"FAILED" with another message** | Steam's reason appears in the row and the log. Common ones: item on hold, price below Steam's minimum, or your wallet currency differs from the one selected. |
| **An item I listed doesn't show up in the table any more** | Items you've submitted for listing are hidden for the rest of the session (and count toward your copy cap) so you can't list them twice. Close and reopen the app to reset this. |
| **Listings aren't showing on the Market** | You haven't approved them in the Steam Mobile app yet (section 7). |
| **App won't open on macOS/Linux** | Make sure `python3` and Tk are installed (see section 1), or run it from Terminal with `python3 steam_market_helper.py` to see the error. |
| **"Python is not installed"** | Install it from python.org and, on Windows, tick **Add python.exe to PATH**. |

---

*Fine print: this software is provided as-is, with no warranty. Steam's terms and policies can
change, and you are responsible for how you use your account.*

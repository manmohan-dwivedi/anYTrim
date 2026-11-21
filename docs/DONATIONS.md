# Setting up donations

anYTrim has a **Buy me a coffee** button in Settings and a sponsor button on
the repository. Both point at placeholders until you fill them in. This is
the practical walkthrough.

You do not have to do any of this. The app works identically without it,
and nothing in anYTrim is gated behind payment.

---

## Which platform?

| | Fee | Payout | Needs |
|---|---|---|---|
| **GitHub Sponsors** | 0% (GitHub takes nothing) | Stripe Connect | Identity + bank details |
| **Buy Me a Coffee** | 5% of each payment | PayPal / Stripe / bank | Email + payout account |
| **Ko-fi** | 0% on one-off tips | PayPal / Stripe | Email + payout account |
| **PayPal.me** | Standard PayPal fees | PayPal balance | A PayPal account |

**If you are unsure:** set up Buy Me a Coffee first — it takes about ten
minutes and needs no identity verification to start collecting. Add GitHub
Sponsors later if the project gets traction, because 0% fees matter once
the amounts do.

> India-specific note: GitHub Sponsors payouts run through Stripe Connect,
> which supports India for individuals but asks for PAN and bank details.
> Buy Me a Coffee and Ko-fi both pay out to PayPal, which is usually the
> lower-friction start. Check each platform's current country list before
> committing — these change.

---

## Buy Me a Coffee

1. Sign up at **buymeacoffee.com** and choose a handle. It becomes your
   URL: `buymeacoffee.com/<handle>`. Pick something close to the project or
   your GitHub name — it is hard to change later.
2. **Settings → Payments** → connect PayPal or Stripe. Nothing can be
   received until one is connected.
3. **Settings → Page** → set a short description. Something like:
   *"I build anYTrim, a free lossless video downloader and clipper for
   Windows."*
4. Set the per-coffee amount (default $5; $3 converts better for utilities).
5. Copy your page URL.

## GitHub Sponsors

1. Go to **github.com/sponsors** and click *Join the waitlist* / *Get
   started*. Individual accounts are usually approved quickly.
2. Complete Stripe Connect onboarding — identity and bank details.
3. Create at least one tier. One $3/month tier and a one-off option is
   plenty to begin with.
4. Your URL becomes `github.com/sponsors/<username>`.

## Ko-fi

Same shape as Buy Me a Coffee: sign up, pick a handle, connect PayPal or
Stripe. URL is `ko-fi.com/<handle>`. Worth considering because one-off tips
are fee-free.

---

## Wiring it into anYTrim

### How it is wired right now

`DONATE_URL` points at **GitHub Sponsors**, because that needs no second
account and GitHub takes no cut. The link only starts working once Sponsors
is actually enabled on the account — see the steps above.

### 1. The in-app button — `anytrim/about.py`

```python
GITHUB_USER = "manmohan-dwivedi"

DONATE_URL = f"https://github.com/sponsors/{GITHUB_USER}"
DONATE_LABEL = "Sponsor this project"
```

To use Buy Me a Coffee or Ko-fi instead, change those two lines:

```python
DONATE_URL = "https://www.buymeacoffee.com/<your-handle>"
DONATE_LABEL = "Buy me a coffee"
```

Everything else — the repository link, the issues link, the docs link, the
Windows publisher name on the installer — derives from `GITHUB_USER`, so it
is edited in exactly one place.

While a placeholder is still in place (`is_placeholder()`), the Settings
panel says so out loud rather than opening a dead link. That warning
disappears on its own once the value is real.

### 2. The repository sponsor button — `.github/FUNDING.yml`

```yaml
github: [manmohan-dwivedi]
```

**Only list a platform you have actually signed up for.** An unset or wrong
handle renders as a broken link on the repository page. To add another:

```yaml
github: [manmohan-dwivedi]
buy_me_a_coffee: your-handle
ko_fi: your-handle
```

GitHub shows the heart-shaped Sponsor button within a few minutes of the file
landing on the default branch.

### 3. The README

The **Support the project** section near the bottom carries the same link as
a button. Keep it in step with `about.py` — those are the only two places a
donation URL is written out.

---

## Verifying it works

```powershell
.venv\Scripts\python.exe -c "import anytrim.about as a; print(a.is_placeholder(), a.DONATE_URL)"
```

`False` means you have replaced the placeholders. Then open the app,
**Settings → About & support**, and click the button — it should open your
real page, and the orange warning should be gone.

---

## A note on asking well

The button in anYTrim is deliberately quiet: one line of text, one button,
at the bottom of Settings. No modal on launch, no nag after N downloads, no
feature gating.

That is a choice, and worth keeping. People donate to tools they already
trust; interrupting them to ask is how you lose the trust first. If you
want to raise visibility, put it in the README and in release notes rather
than in the application's path.

If you do accept money, say what it is for. "Covers a domain and some
coffee" is honest and converts better than a silent button.

---

## Tax, briefly

Donations are income in most jurisdictions, even when they are called tips.
Platforms issue payout summaries; keep them. If the amounts become
meaningful, talk to an accountant — this document is not advice, and the
rules differ sharply by country.

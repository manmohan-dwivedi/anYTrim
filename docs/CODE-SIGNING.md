# Code signing and the SmartScreen warning

When someone downloads `anYTrim-Setup-<version>.exe` today, Windows shows:

> **Windows protected your PC** — Microsoft Defender SmartScreen prevented an
> unrecognised app from starting. Publisher: Unknown publisher.

This page explains exactly why, what removes it, what it costs, and how to
wire a certificate into the build when you have one.

---

## Why it happens

SmartScreen asks two questions about an executable:

1. **Who signed it?** An unsigned file has no answer, so the publisher is
   "Unknown".
2. **Has Microsoft seen this file succeed on many machines?** A brand-new
   file has no reputation.

Fail both and you get the blue full-screen prompt. Fail only the second and
you get a milder one that at least names a real publisher.

Nothing in the code causes this and no build flag turns it off. It is purely
a question of identity, and identity on Windows means a certificate issued by
a CA that Microsoft trusts.

---

## What actually fixes it

Ranked by how well they work, with real costs. Prices move — check before
committing.

### 1. EV (Extended Validation) code-signing certificate — immediate fix

An EV certificate carries SmartScreen reputation **from the first signed
build**. No warning, ever, for anyone.

- Roughly **$250–$500 per year** from DigiCert, Sectigo, SSL.com and others.
- Requires a registered business entity in most cases, plus identity
  verification (documents, sometimes a phone call).
- The private key must live on a hardware token or cloud HSM — since mid-2023
  the CA/Browser Forum forbids issuing EV keys as a plain file. A posted USB
  token means signing from one machine, or paying for a cloud signing service.

### 2. Azure Trusted Signing — the cheapest credible route

Microsoft's own signing service. Your build calls an API; the key never
leaves Azure.

- About **$10 per month**, far below a traditional certificate.
- **Individuals can enrol**, not only companies — but Microsoft requires a
  verifiable identity with roughly **three years of public history**, which
  rules out brand-new accounts.
- Certificates are short-lived and renewed automatically, so there is no
  token to lose.
- Reputation behaves like OV rather than EV: the warning softens quickly
  rather than vanishing on day one.

This is the option worth looking at first for a solo open-source project.

### 3. OV (Organisation Validation) certificate — partial fix

- Roughly **$200–$400 per year**, hardware token also required.
- Your name appears instead of "Unknown publisher", which is a real
  improvement — but SmartScreen can still warn until the file accrues
  reputation across enough installs.

### 4. Reputation alone — free, slow, unreliable

Enough people clicking through "Run anyway" eventually builds reputation for
that **exact binary**. Every new release resets it. For a project with modest
download numbers this effectively never arrives.

> [!WARNING]
> A **self-signed** certificate does nothing here. It is not chained to a
> trusted root, so SmartScreen treats the file as unsigned and Windows adds
> an "untrusted publisher" error on top. Do not bother.

---

## Wiring a certificate into the build

`build.ps1` signs both the application and the installer when `-Sign` is
passed and a certificate is configured. Without one, the build still
succeeds — it prints a notice and carries on, so nobody needs a secret to
build anYTrim.

### From the Windows certificate store (hardware token)

```powershell
$env:ANYTRIM_SIGN_THUMBPRINT = "A1B2C3...."   # certmgr.msc -> Details -> Thumbprint
powershell -ExecutionPolicy Bypass -File build.ps1 -Installer -Sign
```

### From a .pfx file

```powershell
$env:ANYTRIM_SIGN_PFX = "C:\certs\anytrim.pfx"
$env:ANYTRIM_SIGN_PFX_PASSWORD = "..."
powershell -ExecutionPolicy Bypass -File build.ps1 -Installer -Sign
```

Both are read from the environment on purpose, so a CI secret never appears
in a command line or in shell history.

### What the build does

- Signs `dist\anYTrim\anYTrim.exe` **before** it is packaged, then the
  finished `anYTrim-Setup-<version>.exe`. Both need a signature; signing only
  the installer still leaves the application unknown.
- Uses SHA-256 and an RFC 3161 timestamp, so signatures stay valid after the
  certificate expires.
- Never fails the build on a signing error — it prints a loud warning
  instead. A timestamp-server outage should not destroy an otherwise good
  build.

`signtool.exe` comes from the Windows SDK. The build finds it on PATH or
under `Windows Kits\10\bin`.

### Checking the result

```powershell
Get-AuthenticodeSignature .\dist\anYTrim-Setup-1.0.0.exe | Format-List Status, SignerCertificate
```

`Status` must be `Valid`.

---

## Until then

The release is unsigned, so the project does the next best things:

- **Publishes a SHA-256 checksum** with every release. `build.ps1 -Installer`
  writes `anYTrim-Setup-<version>.exe.sha256` beside the installer, and the
  release notes carry the same hash. Anyone cautious can verify the download
  matches the build:

  ```powershell
  Get-FileHash .\anYTrim-Setup-1.0.0.exe -Algorithm SHA256
  ```

- **Builds reproducibly from source.** Anyone who does not want to trust a
  binary at all can run `setup.ps1` then `build.ps1` and produce their own.

- **Documents the warning honestly** in the README, rather than pretending it
  is not there or telling people to disable their antivirus. Never tell users
  to turn off SmartScreen or add exclusions — that is worse advice than the
  warning itself.

### A note on winget

Once the repository is public and a release is stable, submitting a manifest
to [microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs) gives
users `winget install anYTrim`. The manifest pins the installer's SHA-256,
and winget verifies it before running, so the usual SmartScreen prompt does
not appear in that path. It is not a substitute for signing, but it is a
clean install route for the people most likely to be put off by a warning.

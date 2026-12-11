#!/usr/bin/env python3
"""Aggregate raw Insightly drop-off CSV exports by error description (Venmo or PayPal).

Raw columns: Segment, Row Average, "App Name;error Desc", <one column per day>.
Never modifies the raw file. For each input X.csv writes, to ./cleaned beside it
(or --outdir): "X - Aggregated.csv" and "X - Audit.txt".
"""
import argparse, csv, json, re, sys
from pathlib import Path

COMBINED = "App Name;error Desc"
FIXED = ("Segment", "Row Average", COMBINED)
CFG_PREFIX = "Request for configuration has failed: "

# Base profile per product. Optional merchant/language columns are appended only when they have data.
PROFILES = {
    "venmo": dict(desc_col="Error Desc", merchant_col="Merchant ID", value="row_avg", apps="by_volume",
                  body_msg="field_first", exclude_sandbox=True, translate=False, decimals=None),
    "paypal": dict(desc_col="error Desc", merchant_col="Merchant IDs", value="daily", apps="alpha",
                   body_msg="error", exclude_sandbox=True, translate=False, decimals=None),
}
# Platform-specific differences seen in the reference files.
OVERRIDES = {
    ("paypal", "ios"): dict(desc_col="Error Desc", translate=True, decimals=4),
}

# ---- localized iOS system messages -> English (PayPal iOS) ----
ASWEB = "ASWebAuthenticationSession failed with "
ASWEB_DOMAIN = "com.apple.AuthenticationServices.WebAuthenticationSession"
ASWEB_LANG = [("Impossibile completare", "Italian"), ("Der Vorgang konnte nicht abgeschlossen", "German"),
              ("L’opération n’a pas pu", "French"), ("No se ha podido completar", "Spanish"),
              ("No se pudo completar", "Spanish"), ("تعذر إكمال العملية", "Arabic"),
              ("A operação não pôde", "Portuguese"), ("未能完成操作", "Chinese")]
PHRASES = {
    "Die Netzwerkverbindung wurde unterbrochen.": ("The network connection was lost.", "German"),
    "La conexión de red se perdió.": ("The network connection was lost.", "Spanish"),
    "La conexión de red se ha perdido.": ("The network connection was lost.", "Spanish"),
    "La connessione è stata persa.": ("The network connection was lost.", "Italian"),
    "La connexion réseau a été perdue.": ("The network connection was lost.", "French"),
    "Zeitüberschreitung bei der Anforderung.": ("The request timed out.", "German"),
    "请求超时。": ("The request timed out.", "Chinese"),
    "Se agotó el tiempo de espera.": ("The request timed out.", "Spanish"),
    "Se ha agotado el tiempo de espera.": ("The request timed out.", "Spanish"),
    "Tempo di richiesta scaduto.": ("The request timed out.", "Italian"),
    "La requête a expiré.": ("The request timed out.", "French"),
    "Aufgrund eines TLS-Fehlers ist die sichere Verbindung fehlgeschlagen.":
        ("A TLS error caused the secure connection to fail.", "German"),
}
PREFIXES = [  # (localized/variant prefix, English prefix, language); remainder of the text is kept
    ("No se pudo completar la operación.", "The operation could not be completed.", "Spanish"),
    ("Der Vorgang konnte nicht abgeschlossen werden.", "The operation could not be completed.", "German"),
    ("The operation couldn’t be completed.", "The operation could not be completed.", "English"),
]
_PUNCT_OK = set("’‘“”–—…·•")


def translate(err):
    """Return (english_text, language). language is 'UNKNOWN' for non-ASCII text we can't map."""
    if err.startswith(ASWEB):
        rest = err[len(ASWEB):]
        lang = next((l for sub, l in ASWEB_LANG if rest.startswith(sub)), None)
        if lang is None and re.match(r"The operation could(n’t| not) be completed", rest):
            lang = "English"
        code = re.search(r"(\d+)", rest.replace(ASWEB_DOMAIN, ""))
        if lang and code:
            return f"{ASWEB}The operation could not be completed. ({ASWEB_DOMAIN} error {code.group(1)}.)", lang
        return err, "UNKNOWN"
    if err in PHRASES:
        return PHRASES[err]
    for pre, eng, lang in PREFIXES:
        if err.startswith(pre):
            return eng + err[len(pre):], lang
    if any(ord(c) > 127 and c not in _PUNCT_OK and not c.isspace() for c in err):
        return err, "UNKNOWN"
    return err, "English"


def detect_product(path: Path):
    n = path.name.lower()
    hits = [p for p in PROFILES if p in n]
    return hits[0] if len(hits) == 1 else None


def detect_platform(path: Path):
    m = re.findall(r"\b(ios|android)\b", path.name.lower())
    return m[0] if len(set(m)) == 1 else None


def normalize_error(text, mode):
    """Unwrap Braintree 'Unexpected code Response{... /merchants/<id>/ ...} with body {json}' (optionally
    prefixed 'Request for configuration has failed: ') into the inner message + merchant id.
    mode 'error': use error.message.  mode 'field_first': use fieldErrors[0].message when fieldErrors is
    non-empty (leave the text untouched if that entry has no direct message); else error.message.
    Anything that doesn't parse is returned unchanged."""
    inner = text[len(CFG_PREFIX):] if text.startswith(CFG_PREFIX) else text
    if inner.startswith("Unexpected code Response{") and " with body " in inner:
        m = re.search(r"/merchants/([A-Za-z0-9]+)/", inner)
        try:
            j = json.loads(inner.split(" with body ", 1)[1])
            e = j.get("error")
            msg = e.get("message") if isinstance(e, dict) else e
            fe = j.get("fieldErrors") or []
            if mode == "field_first" and fe:
                m2 = fe[0].get("message") if isinstance(fe[0], dict) else None
                if not m2:
                    return text, None
                msg = m2
            if isinstance(msg, str) and msg:
                return msg, (m.group(1) if m else None)
        except (ValueError, AttributeError):
            pass
    return text, None


def clean(path: Path, product: str, platform):
    prof = dict(PROFILES[product]); prof.update(OVERRIDES.get((product, platform), {}))
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames or []
    if not rows:
        raise ValueError("no data rows")
    for c in FIXED:
        if c not in header:
            raise ValueError(f"missing expected column '{c}'; found {header[:5]}")
    days = [c for c in header if c not in FIXED]
    if not days:
        raise ValueError("no daily columns found")

    groups, bad, excluded, unknown, raw_total, n_translated = {}, [], [], [], 0.0, 0
    translations = []
    for i, r in enumerate(rows, start=2):  # file line number
        combined = (r[COMBINED] or "").strip()
        if ";" not in combined:
            bad.append((i, "no ';' separator", combined)); continue
        try:
            row_avg = float(r["Row Average"])
            # venmo: use the file's (2dp-rounded) Row Average; paypal: exact per-day average over all day columns
            avg = row_avg if prof["value"] == "row_avg" else sum(float(r[d] or 0) for d in days) / len(days)
        except ValueError:
            bad.append((i, "non-numeric value", combined)); continue
        app, err = (s.strip() for s in combined.split(";", 1))
        if prof["exclude_sandbox"] and "sandbox" in err.lower():
            excluded.append((i, row_avg, combined)); continue
        raw_total += row_avg
        err, mid = normalize_error(err, prof["body_msg"])
        lang = None
        if prof["translate"]:
            new, lang = translate(err)
            if new != err:
                n_translated += 1; translations.append((i, lang, err, new))
            if lang == "UNKNOWN": unknown.append((i, err))
            err = new
        g = groups.setdefault(err, {"total": 0.0, "apps": {}, "mids": [], "langs": []})
        g["total"] += avg
        g["apps"][app] = g["apps"].get(app, 0.0) + avg
        if mid and mid not in g["mids"]:
            g["mids"].append(mid)  # raw order = largest first
        if lang and lang not in g["langs"]:
            g["langs"].append(lang)  # first appearance in raw file order

    has_mid = any(g["mids"] for g in groups.values())
    out = []
    for err, g in groups.items():
        if prof["apps"] == "alpha":
            apps = sorted(g["apps"])
        else:
            apps = [a for a, _ in sorted(g["apps"].items(), key=lambda kv: -kv[1])]
        if prof["value"] == "row_avg":
            total = round(g["total"], 2)
        else:
            total = round(g["total"], prof["decimals"]) if prof["decimals"] else g["total"]
        row = [total, ", ".join(apps), err]
        if has_mid:
            row.append(", ".join(g["mids"]))
        if prof["translate"]:
            row.append(", ".join(g["langs"]))
        out.append(row)
    out.sort(key=lambda t: -t[0])
    cols = ["Error instance per day", "App Name", prof["desc_col"]]
    if has_mid: cols.append(prof["merchant_col"])
    if prof["translate"]: cols.append("Languages")
    return dict(rows=rows, days=days, out=out, bad=bad, excluded=excluded, unknown=unknown,
                raw_total=raw_total, cols=cols, translated=n_translated, translations=translations, prof=prof)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+", help="raw CSV file(s)")
    ap.add_argument("--product", choices=PROFILES, help="venmo or paypal (default: detect from file name)")
    ap.add_argument("--platform", choices=["ios", "android"], help="default: detect from file name")
    ap.add_argument("--outdir", help="output folder (default: 'cleaned' beside each raw file)")
    a = ap.parse_args()
    status = 0
    for p in map(Path, a.inputs):
        product = a.product or detect_product(p)
        platform = a.platform or detect_platform(p)
        if not product:
            print(f"FAILED {p.name}: can't tell Venmo vs PayPal from the file name; pass --product", file=sys.stderr)
            status = 1; continue
        if not platform:
            print(f"WARNING {p.name}: can't tell iOS vs Android from the file name; using base {product} profile "
                  f"(pass --platform to be sure)", file=sys.stderr)
        outdir = Path(a.outdir) if a.outdir else p.parent / "cleaned"
        outdir.mkdir(parents=True, exist_ok=True)
        try:
            R = clean(p, product, platform)
        except Exception as e:
            print(f"FAILED {p.name}: {e}", file=sys.stderr); status = 1; continue
        out_csv = outdir / f"{p.stem} - Aggregated.csv"
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(R["cols"]); w.writerows(R["out"])
        out_total = sum(r[0] for r in R["out"])
        diff = abs(out_total - R["raw_total"])
        ok = diff <= 0.005 * len(R["rows"]) and not R["unknown"] and not R["bad"]  # raw Row Average is 2dp-rounded
        audit = [
            f"Raw file: {p}", f"Output:   {out_csv}", f"Profile: {product} / {platform or 'platform unknown'}",
            f"Raw data rows: {len(R['rows'])}  (daily columns: {len(R['days'])}, {R['days'][0]} .. {R['days'][-1]})",
            f"Rows skipped (malformed): {len(R['bad'])}",
            f"Rows excluded (sandbox): {len(R['excluded'])}  (Row Average total {sum(x[1] for x in R['excluded']):.2f})",
            f"Rows translated/normalized to English: {R['translated']}",
            f"Unmapped non-English messages (kept as is, REVIEW): {len(R['unknown'])}",
            f"Distinct errors in output: {len(R['out'])}",
            f"Sum of Row Average (raw, after exclusions): {R['raw_total']:.2f}",
            f"Sum of output column:           {out_total:.2f}",
            f"Difference: {diff:.4f}  -> {'OK' if ok else 'CHECK'}",
        ] + [f"  skipped line {i}: {why}: {c}" for i, why, c in R["bad"]] \
          + [f"  excluded line {i} ({v}): {c[:160]}" for i, v, c in R["excluded"]] \
          + [f"  UNMAPPED line {i}: {c[:160]}" for i, c in R["unknown"]] \
          + [f"  TRANSLATED line {i} ({lang}): {o[:160]} -> {n[:160]}" for i, lang, o, n in R["translations"]]
        (outdir / f"{p.stem} - Audit.txt").write_text("\n".join(audit) + "\n", encoding="utf-8")
        print(f"{p.name}: [{product}/{platform}] {len(R['rows'])} rows -> {len(R['out'])} errors | "
              f"{out_csv.name} | audit {'OK' if ok else 'CHECK'}")
    sys.exit(status)


if __name__ == "__main__":
    main()

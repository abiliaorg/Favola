# -*- coding: utf-8 -*-
"""Build the anonymized supplementary material for the paper submission.

Creates a staging copy outside the repository in which:
  - participants are identified only by study codes (TI01-TI27, IT01-IT21);
  - original IDs, experimenter/station names, absolute dates, debug logs,
    stimulus videos (narrator's face), MT test booklets (copyrighted) and
    pictogram image files are left out;
  - the analysis pipeline is re-run from the raw anonymized data, and its
    outputs are compared with the original ones before zipping.

Usage:  python supplementary/build_supplementary.py [STAGING_DIR]
Output: supplementary/FAVOLA_supplementary_anonymous.zip
"""
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
STUDY_SRC = ROOT / "study"
GAZE_SRC = ROOT / "data" / "02_gaze"
REC_SRC = ROOT / "data" / "01_record"
OUT_ZIP = ROOT / "supplementary" / "FAVOLA_supplementary_anonymous.zip"
README_SRC = ROOT / "supplementary" / "README_supplementary.md"

STAGE_PARENT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="favola_supp_"))
STAGE = STAGE_PARENT / "FAVOLA-supplementary"

_map = json.loads((STUDY_SRC / "mappatura_soggetti.json").read_text(encoding="utf-8"))
MAPPING = _map["mapping"]                      # original ID -> study code

# station folders renamed to neutral labels; sort order preserved (bene1<bene2<fra1<fra2)
FOLDERS = {"data_bene1": "data_A1", "data_bene2": "data_A2", "data_fra1": "data_B1", "data_fra2": "data_B2"}
# collection days shifted to a fictitious date; order and time of day preserved
DAYS = {"20260704": "20000101", "20260705": "20000102", "20260706": "20000103"}

SCRIPTS = ["aoi_lib.py", "make_transcripts.py", "score_tests.py", "aoi_engine.py", "aoi_correlations.py",
           "make_question_windows.py", "question_gaze.py", "question_extra.py", "temporal_word_analysis.py",
           "subject_profiles.py", "aoi_sensitivity.py", "stats_robustness.py", "review_robustness.py",
           "make_paper_figures.py"]
PIPELINE = ["make_transcripts.py", "score_tests.py", "aoi_engine.py", "aoi_correlations.py",
            "make_question_windows.py", "question_gaze.py", "question_extra.py", "temporal_word_analysis.py",
            "subject_profiles.py", "aoi_sensitivity.py", "stats_robustness.py", "review_robustness.py",
            "make_paper_figures.py"]

FORBIDDEN = re.compile(
    r"Gelsomini|Mirko|Fusco|Francesca|Benedetta|\bNegri\b|Alippi|Capatti|Mangiatordi|\bSUPSI\b|\bBicocca\b|"
    r"\bPolimi\b|Perlasca|data_bene|data_fra|C:\\\\Users|C:/Users|/c/Users|"
    r"(?<![\d.])2026-07-0[4-6]|(?<![\d.])2026070[4-6](?!\d)",
    re.I)


def norm_pid(p):
    return str(p).strip("`").strip().upper()


def code_of(pid):
    return MAPPING.get(norm_pid(pid))


# ---------------------------------------------------------------- data
def build_gaze():
    n = 0
    for src_name, dst_name in FOLDERS.items():
        dst = STAGE / "data" / "02_gaze" / dst_name
        dst.mkdir(parents=True, exist_ok=True)
        for f in sorted((GAZE_SRC / src_name).glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            code = code_of(d.get("participantId", ""))
            if not code:
                continue                     # rehearsal, excluded or never-mapped recordings
            m = re.match(r"(\d{8})_(\d{6})_.+?_(\d)_(\w+?)_(text|images)\.json$", f.name)
            assert m, f.name
            day, hms, cls, story, typ = m.groups()
            d["participantId"] = code
            d.pop("date", None)              # absolute timestamp of the session
            name = f"{DAYS[day]}_{hms}_{code}_{cls}_{story}_{typ}.json"
            (dst / name).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            n += 1
    return n


def build_record():
    dst = STAGE / "data" / "01_record"
    dst.mkdir(parents=True, exist_ok=True)
    for f in sorted(REC_SRC.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for k in ("__debugLog", "exportedAt"):
            d.pop(k, None)
        (dst / f.name).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def build_study_inputs():
    st = STAGE / "study"
    (st / "scripts").mkdir(parents=True, exist_ok=True)
    # answers: keep only analyzed children, re-keyed by study code
    wb = openpyxl.load_workbook(STUDY_SRC / "test.xlsx")
    out = openpyxl.Workbook()
    out.properties.creator = "anonymous"
    out.properties.lastModifiedBy = "anonymous"
    ws = out.active
    ws.title = "PROVE"
    rows = list(wb["PROVE"].iter_rows(values_only=True))
    ws.append(rows[0])
    kept = 0
    for r in rows[1:]:
        if not r[0]:
            continue
        code = code_of(r[0])
        if code:
            ws.append((code,) + tuple(r[1:]))
            kept += 1
    ws2 = out.create_sheet("Risposte")
    for r in wb["Risposte"].iter_rows(values_only=True):
        ws2.append(r)
    out.save(st / "test.xlsx")
    # demographics
    with open(STUDY_SRC / "demo.csv", newline="", encoding="utf-8-sig") as fh:
        demo = {}
        for row in csv.DictReader(fh, delimiter="\t"):
            code = code_of(row["ID"])
            if code:
                demo[code] = (row["AGE"].strip(), row["SEX"].strip())
    with open(st / "demo.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["ID", "AGE", "SEX"])
        for code in sorted(demo):
            w.writerow([code, *demo[code]])
    # identity mapping: the released data already use study codes
    codes = sorted(MAPPING.values())
    (st / "mappatura_soggetti.json").write_text(json.dumps(
        {"mapping": {c: c for c in codes}, "excluded": {}, "alias": {},
         "_note": "Released data are already keyed by study code (TI = text first, IT = pictograms first)."},
        indent=2), encoding="utf-8")
    for name in ("chiave_derivata.json", "aoi_params.json"):
        shutil.copy2(STUDY_SRC / name, st / name)
    return kept, len(demo)


def sanitize_script(text, name):
    rep = [
        (r'r"^[BF]\d+$"', r'r"^(TI|IT)\d+$"'),
        ('if pid[0] == "B":', 'if pid.startswith("TI"):'),
        ('"track": pid[0],', '"track": pid[:2],'),
        ('STUDY.parent / "paper" / "figures"', 'STUDY.parent / "figures"'),
        # sensitivity check excluding the child with the lowest-quality gaze data
        ('x[0] != "B5"', f'x[0] != "{MAPPING["B5"]}"'),
        ('senza B5', f'senza {MAPPING["B5"]}'),
        ('d_noB5', 'd_noLowQ'),
        ('participants (all, post F4=F6 merge)', 'participants (analyzed)'),
    ]
    for a, b in rep:
        text = text.replace(a, b)
    return text


def build_scripts():
    dst = STAGE / "study" / "scripts"
    for s in SCRIPTS:
        t = (STUDY_SRC / "scripts" / s).read_text(encoding="utf-8")
        (dst / s).write_text(sanitize_script(t, s), encoding="utf-8")


def build_software():
    sw = STAGE / "software"
    (sw / "gaze").mkdir(parents=True)
    (sw / "web").mkdir()
    for f in ("server.js", "package.json", "package-lock.json", "launch.js", "launch.bat", "stop.ps1"):
        shutil.copy2(ROOT / f, sw / f)
    shutil.copy2(ROOT / "gaze" / "tobii_gaze.py", sw / "gaze" / "tobii_gaze.py")
    shutil.copytree(ROOT / "install", sw / "install")
    shutil.copy2(ROOT / "web" / "index.html", sw / "web" / "index.html")
    for mod in ("session", "analysis"):
        shutil.copytree(ROOT / "web" / mod, sw / "web" / mod)
    rec = sw / "web" / "record"
    (rec / "assets").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "web" / "record" / "index.html", rec / "index.html")
    for f in ("index.js", "index.css", "word-images.json"):
        shutil.copy2(ROOT / "web" / "record" / "assets" / f, rec / "assets" / f)
    (rec / "assets" / "images").mkdir(exist_ok=True)
    (rec / "assets" / "images" / "README.txt").write_text(
        "Pictogram image files are not included in the review package for size reasons.\n"
        "word-images.json lists the word-to-image mapping used by FAVOLA; the pictograms are\n"
        "ARASAAC symbols (https://arasaac.org, CC BY-NC-SA). The full image set ships with the\n"
        "public software release.\n", encoding="utf-8")


# ---------------------------------------------------------------- run + verify
def run_pipeline():
    log = []
    for s in PIPELINE:
        r = subprocess.run([sys.executable, "-X", "utf8", s], cwd=STAGE / "study" / "scripts",
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        log.append(f"### {s} (exit {r.returncode})\n{r.stdout}\n{r.stderr}")
        if r.returncode != 0:
            (STAGE_PARENT / "pipeline_log.txt").write_text("\n".join(log), encoding="utf-8")
            raise SystemExit(f"pipeline failed at {s}:\n{r.stderr[-2000:]}")
    (STAGE_PARENT / "pipeline_log.txt").write_text("\n".join(log), encoding="utf-8")


def verify():
    import pandas as pd
    problems = []
    a = pd.read_excel(STUDY_SRC / "risultati_test.xlsx", sheet_name="Punteggi")
    b = pd.read_excel(STAGE / "study" / "risultati_test.xlsx", sheet_name="Punteggi")
    cols = [c for c in a.columns if c not in ("ID orig.",)]
    a = a[cols].sort_values([cols[0], "Storia"]).reset_index(drop=True)
    b = b[cols].sort_values([cols[0], "Storia"]).reset_index(drop=True)
    if not a.equals(b):
        problems.append("risultati_test.xlsx differs")
    for name in ("aoi_scores.csv", "question_gaze.csv", "timecourse.csv", "word_gaze.csv", "item_analysis.csv"):
        fa, fb = STUDY_SRC / name, STAGE / "study" / name
        if not fb.exists():
            problems.append(f"{name} missing")
            continue
        x, y = pd.read_csv(fa), pd.read_csv(fb)
        drop = [c for c in x.columns if c.lower() in ("pid", "id orig.", "id_orig", "orig")]
        x, y = x.drop(columns=drop, errors="ignore"), y.drop(columns=drop, errors="ignore")
        if x.shape != y.shape:
            problems.append(f"{name}: shape {x.shape} vs {y.shape}")
            continue
        num = x.select_dtypes("number").columns
        diff = (x[num].fillna(-999) - y[num].fillna(-999)).abs().max().max() if len(num) else 0
        if diff > 1e-6:
            problems.append(f"{name}: max numeric diff {diff}")
    return problems


def scan():
    hits = []
    for f in STAGE.rglob("*"):
        if f.is_file() and f.suffix.lower() in (".py", ".json", ".csv", ".txt", ".md", ".html", ".js", ".css",
                                                ".bat", ".ps1", ".xlsx"):
            if f.suffix == ".xlsx":
                with zipfile.ZipFile(f) as z:
                    s = " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
            else:
                s = f.read_text(encoding="utf-8", errors="replace")
            for m in FORBIDDEN.finditer(s):
                hits.append(f"{f.relative_to(STAGE)}: ...{s[max(0, m.start()-40):m.end()+40]}...")
    return hits


def main():
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    ng = build_gaze()
    build_record()
    kept, nd = build_study_inputs()
    build_scripts()
    build_software()
    print(f"staged: {ng} gaze recordings, {kept} answer rows, {nd} demographic rows -> {STAGE}")
    run_pipeline()
    problems = verify()
    print("verification:", "OK" if not problems else problems)
    shutil.copy2(README_SRC, STAGE / "README.md")
    (STAGE / "docs").mkdir()
    shutil.copy2(ROOT / "supplementary" / "technical_evaluation_full.pdf", STAGE / "docs" / "technical_evaluation_full.pdf")
    hits = scan()
    if hits:
        print("IDENTIFYING STRINGS FOUND:\n" + "\n".join(hits[:60]))
        raise SystemExit(1)
    if problems:
        raise SystemExit("not zipped: verification failed")
    OUT_ZIP.unlink(missing_ok=True)
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(STAGE.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(STAGE.parent))
    print(f"zip: {OUT_ZIP} ({OUT_ZIP.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()

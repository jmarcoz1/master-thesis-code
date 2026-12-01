#!/usr/bin/env python3
"""Corrector automático de exámenes ACTaaS.

Construye un directorio de corrección limpio a partir de la plantilla oficial del profesor, copia solo el código
del alumno (src/exam/*.py), ejecuta pytest con las pruebas oficiales, calcula la nota y publica las métricas en el
Prometheus Pushgateway. Sale con código 0 si el alumno aprueba y 1 si suspende.

Integridad de las pruebas: con --expected-tests-sha256 (la huella que el Jenkinsfile calcula sobre tests/ en el commit
exacto de la plantilla en Gitea), justo antes de ejecutar pytest se calcula la huella de la carpeta tests/ que se va a
ejecutar y se compara; se calcula otra vez al terminar, por si el código del alumno la modificó durante la ejecución.
Si alguna no coincide, no se publican métricas, se escribe tests-integrity.json y se sale con código 3.
La huella es la de verify-tests-hash.sh: sha256 de las líneas "<sha256>  ./<ruta>" ordenadas por ruta (LC_ALL=C).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

REQUIRED = ["exam.yaml", "src/exam/fibonacci.py"]
INTEGRITY_EXIT = 3


class TreeError(Exception):
    pass


def tests_digest(folder):
    """Huella de árbol de una carpeta, idéntica a verify-tests-hash.sh. None si la carpeta no existe."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    rows = []
    for root, dirs, files in os.walk(folder, followlinks=False):
        for name in dirs + files:
            full = Path(root) / name
            rel = "./" + full.relative_to(folder).as_posix()
            if full.is_symlink() or not (full.is_dir() or full.is_file()):
                raise TreeError(f"entrada no regular: {rel}")
            if any(c in rel for c in "\n\t\\\""):
                raise TreeError(f"nombre de archivo no admitido: {rel!r}")
        for name in files:
            full = Path(root) / name
            data = full.read_bytes()
            rows.append(("./" + full.relative_to(folder).as_posix(),
                         hashlib.sha256(data).hexdigest(), hashlib.md5(data).hexdigest()))
    rows.sort(key=lambda r: r[0].encode("utf-8", "surrogateescape"))
    tree = hashlib.sha256("".join(f"{h}  {p}\n" for p, h, _ in rows).encode("utf-8", "surrogateescape")).hexdigest()
    tmd5 = hashlib.md5("".join(f"{m}  {p}\n" for p, _, m in rows).encode("utf-8", "surrogateescape")).hexdigest()
    return {"tree_sha256": tree, "tree_md5": tmd5, "files": len(rows),
            "manifest": {p: {"sha256": h, "md5": m} for p, h, m in rows}}


def read_simple_yaml(path):
    """Lee pares clave: valor de primer nivel (suficiente para exam.yaml, sin dependencias)."""
    data = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line.startswith((" ", "-")):
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip().strip('"').strip("'")
    return data


def structure_errors(student_dir, exam, student):
    errors = []
    if not student_dir.is_dir():
        return ["repositorio no encontrado o no clonable"]
    for rel in REQUIRED:
        if not (student_dir / rel).is_file():
            errors.append(f"falta {rel}")
    meta = student_dir / "exam.yaml"
    if meta.is_file():
        m = read_simple_yaml(meta)
        if m.get("exam") != exam:
            errors.append(f"exam.yaml: exam={m.get('exam')!r}, se esperaba {exam!r}")
        if m.get("language", "python") != "python":
            errors.append("exam.yaml: language debe ser python")
        if m.get("student") != student:
            print(f"AVISO: exam.yaml student={m.get('student')!r} no coincide con {student!r}", file=sys.stderr)
    return errors


def junit_failure(path, name, message):
    suite = ET.Element("testsuite", name="estructura", tests="1", failures="1", errors="0", skipped="0")
    case = ET.SubElement(suite, "testcase", classname="estructura", name=name)
    ET.SubElement(case, "failure", message=message).text = message
    root = ET.Element("testsuites")
    root.append(suite)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def count_official_tests(python, template_dir):
    out = subprocess.run([python, "-m", "pytest", "--collect-only", "-o", "addopts=", "-p", "no:cacheprovider", "tests"],
                         cwd=template_dir, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(template_dir / "src")})
    m = re.search(r"collected (\d+) item", out.stdout)
    return int(m.group(1)) if m else 0


def parse_junit(path):
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    total = failed = skipped = 0
    for s in suites:
        total += int(s.get("tests", 0))
        failed += int(s.get("failures", 0)) + int(s.get("errors", 0))
        skipped += int(s.get("skipped", 0))
    return total, total - failed - skipped, failed


def push_metrics(url, exam, student, build, r):
    lines = []
    def metric(name, help_, value, type_="gauge"):
        lines.extend([f"# HELP {name} {help_}", f"# TYPE {name} {type_}", f"{name} {value}"])
    metric("actaas_exam_tests_total", "Pruebas oficiales ejecutadas", r["total"])
    metric("actaas_exam_tests_passed", "Pruebas superadas", r["passed"])
    metric("actaas_exam_tests_failed", "Pruebas falladas o con error", r["failed"])
    metric("actaas_exam_score", "Nota normalizada (0-1)", r["score"])
    metric("actaas_exam_pass", "1 si aprueba (todas las pruebas superadas), 0 si suspende", r["pass"])
    metric("actaas_exam_structure_ok", "1 si la estructura del proyecto es correcta", r["structure_ok"])
    metric("actaas_exam_duration_seconds", "Duración de la corrección", f"{r['duration']:.3f}")
    metric("actaas_exam_last_build", "Número de build de Jenkins de la última corrección", build)
    metric("actaas_exam_last_run_timestamp_seconds", "Momento de la última corrección", f"{time.time():.0f}")
    body = ("\n".join(lines) + "\n").encode()
    target = f"{url.rstrip('/')}/metrics/job/actaas_exam/exam/{exam}/student/{student}"
    req = urllib.request.Request(target, data=body, method="PUT", headers={"Content-Type": "text/plain"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        print(f"Métricas publicadas en el Pushgateway ({resp.status})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exam", required=True)
    ap.add_argument("--student", required=True)
    ap.add_argument("--student-dir", required=True, type=Path)
    ap.add_argument("--template-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--build", default="0")
    ap.add_argument("--timeout", default="2")
    ap.add_argument("--pushgateway", default=os.environ.get("PUSHGATEWAY_URL", ""))
    ap.add_argument("--expected-tests-sha256", default="",
                    help="huella de tests/ en el commit de la plantilla; si no coincide con la ejecutada, sale con 3")
    a = ap.parse_args()

    start = time.time()
    a.out, a.student_dir, a.template_dir = a.out.resolve(), a.student_dir.resolve(), a.template_dir.resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    junit = a.out / "junit.xml"
    python = sys.executable
    errors = structure_errors(a.student_dir, a.exam, a.student)
    integrity = {"folder": "tests", "expected_tree_sha256": a.expected_tests_sha256, "result": "SIN_EJECUCION"}

    def integrity_stop(result, detail):
        integrity.update({"result": result, "detail": detail})
        (a.out / "tests-integrity.json").write_text(json.dumps(integrity, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"INTEGRIDAD DE LAS PRUEBAS {a.student}: {result}: {detail}")
        junit_failure(junit, "integridad_de_las_pruebas", f"{result}: {detail}")
        r = {"total": 0, "passed": 0, "failed": 0, "structure_ok": 0, "score": 0.0, "pass": 0,
             "duration": time.time() - start, "exam": a.exam, "student": a.student, "build": a.build,
             "errors": errors + [f"integridad de las pruebas: {result}"], "tests_integrity": result}
        (a.out / "result.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"RESULTADO {a.student}: SIN NOTA (integridad de las pruebas); no se publican métricas")
        return INTEGRITY_EXIT

    if errors:
        msg = "; ".join(errors)
        print(f"ESTRUCTURA INCORRECTA: {msg}")
        junit_failure(junit, "estructura_del_proyecto", msg)
        total = count_official_tests(python, a.template_dir) or 1
        r = {"total": total, "passed": 0, "failed": total, "structure_ok": 0}
    else:
        work = a.out / "grading"
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(a.template_dir, work, ignore=shutil.ignore_patterns(".git"))
        # Solo el código del alumno: los tests, pyproject y conftest oficiales no se pueden sustituir.
        for f in (a.student_dir / "src" / "exam").glob("*.py"):
            if f.name != "conftest.py":
                shutil.copy2(f, work / "src" / "exam" / f.name)
        try:
            before = tests_digest(work / "tests")
        except TreeError as e:
            return integrity_stop("NO_ADMITIDA", str(e))
        if before is None:
            return integrity_stop("AUSENTE", "la plantilla no tiene carpeta tests/")
        integrity.update({"executed_tree_sha256": before["tree_sha256"], "executed_tree_md5": before["tree_md5"],
                          "files": before["files"], "manifest": before["manifest"]})
        print(f"Pruebas ejecutadas: {before['files']} archivos, sha256 de árbol {before['tree_sha256']} "
              f"(md5 {before['tree_md5']})")
        if a.expected_tests_sha256 and before["tree_sha256"] != a.expected_tests_sha256:
            return integrity_stop("NO_COINCIDE", f"se esperaba {a.expected_tests_sha256} (plantilla) y se iba a "
                                                 f"ejecutar {before['tree_sha256']}")
        cmd = [python, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-o", f"timeout={a.timeout}",
               "-o", "timeout_method=signal", f"--junitxml={junit}", "-o", f"junit_suite_name={a.student}"]
        print("Ejecutando:", " ".join(cmd))
        subprocess.run(cmd, cwd=work, env={**os.environ, "PYTHONPATH": str(work / "src")}, timeout=600)
        try:
            after = tests_digest(work / "tests")
        except TreeError as e:
            return integrity_stop("MODIFICADA_DURANTE_LA_EJECUCION", str(e))
        after_sha = after["tree_sha256"] if after else "ausente"
        integrity["executed_tree_sha256_after"] = after_sha
        if after_sha != before["tree_sha256"]:
            return integrity_stop("MODIFICADA_DURANTE_LA_EJECUCION",
                                  f"antes {before['tree_sha256']}, después {after_sha}")
        integrity["result"] = "COINCIDE" if a.expected_tests_sha256 else "SIN_REFERENCIA"
        if not junit.is_file():
            junit_failure(junit, "ejecucion_de_pytest", "pytest no generó el informe JUnit")
        total, passed, failed = parse_junit(junit)
        r = {"total": total, "passed": passed, "failed": failed, "structure_ok": 1}

    r["score"] = round(r["passed"] / r["total"], 4) if r["total"] else 0.0
    r["pass"] = 1 if r["structure_ok"] and r["total"] and r["passed"] == r["total"] else 0
    r["duration"] = time.time() - start
    r.update({"exam": a.exam, "student": a.student, "build": a.build, "errors": errors,
              "tests_integrity": integrity["result"]})
    (a.out / "tests-integrity.json").write_text(json.dumps(integrity, indent=2, ensure_ascii=False), encoding="utf-8")
    (a.out / "result.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    verdict = "APROBADO" if r["pass"] else "SUSPENSO"
    print(f"RESULTADO {a.student}: {verdict}  {r['passed']}/{r['total']}  nota={r['score'] * 10:.2f}")
    if a.pushgateway:
        # Igual que run-tests (C): si el Pushgateway no responde se avisa, pero el veredicto no cambia.
        try:
            push_metrics(a.pushgateway, a.exam, a.student, a.build, r)
        except Exception as e:  # noqa: BLE001
            print(f"AVISO: Pushgateway no disponible ({e})", file=sys.stderr)
    return 0 if r["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())

#!/bin/bash
# ACTaaS, corrección de exámenes: huella reproducible de una carpeta de pruebas.
#
# Huella de árbol (sha256): sha256 de la lista "<sha256 del archivo>  ./<ruta relativa>", una línea por archivo
# regular y ordenada por ruta con LC_ALL=C. Es exactamente lo que da, dentro de la carpeta:
#   find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | sha256sum
# (en macOS: find . -type f -print0 | LC_ALL=C sort -z | xargs -0 shasum -a 256 | shasum -a 256)
# La huella md5 es la misma construcción con md5sum y solo es informativa (la comparación usa sha256).
# Se incluyen todos los archivos, también los ocultos; no se excluye nada. Los directorios vacíos no cuentan
# (Git no los guarda). Los enlaces simbólicos, submódulos u otras entradas no regulares son un error, porque
# podrían hacer que se ejecute algo distinto de lo que se ha calculado.
#
# Uso:
#   verify-tests-hash.sh --dir DIR [opciones]                         carpeta tal como está en disco
#   verify-tests-hash.sh --repo REPO [--commit REF] [--path tests] [opciones]
#                         carpeta PATH en el commit REF (por defecto HEAD), leída de los objetos de Git y no del
#                         árbol de trabajo, de modo que cambios locales sin commit no la alteran
# Opciones:
#   --expect SHA256   compara la huella calculada con la esperada (p. ej., la de tests-integrity.json del build)
#   --json FILE       escribe el resultado en JSON (huellas por archivo incluidas)
#   --env FILE        escribe clave=valor (commit, tree_sha256, tree_md5, files, result) para el Jenkinsfile
#   --label TEXTO     etiqueta del resultado (referencia, alumno...)
#   --quiet           no imprime la lista de archivos
# Códigos de salida: 0 calculada (y coincide, si hay --expect); 3 no coincide; 4 la carpeta no existe;
#                    2 error de uso o entradas no admitidas.
set -uo pipefail
DIR= REPO= REF=HEAD SUB=tests EXPECT= JSON= ENVF= LABEL=pruebas QUIET=0
usage() { sed -n '2,27p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
while (($#)); do case $1 in
  --dir) DIR=$2; shift;; --repo) REPO=$2; shift;; --commit) REF=$2; shift;; --path) SUB=${2%/}; shift;;
  --expect) EXPECT=$2; shift;; --json) JSON=$2; shift;; --env) ENVF=$2; shift;; --label) LABEL=$2; shift;;
  --quiet) QUIET=1;; -h|--help) usage;; *) echo "argumento desconocido: $1" >&2; exit 2;;
esac; shift; done
[[ -n $DIR || -n $REPO ]] && [[ -z $DIR || -z $REPO ]] || usage
[[ -z $EXPECT || $EXPECT =~ ^[0-9a-f]{64}$ ]] || { echo "--expect debe ser un sha256 en hexadecimal" >&2; exit 2; }
export LC_ALL=C
# Portátil: Linux (coreutils) y macOS (shasum, md5). Ambos imprimen "<hash>  -" al leer de la entrada estándar.
if command -v sha256sum >/dev/null; then h256() { sha256sum | cut -d' ' -f1; }; else h256() { shasum -a 256 | cut -d' ' -f1; }; fi
if command -v md5sum >/dev/null; then hmd5() { md5sum | cut -d' ' -f1; }; else hmd5() { md5 -q; }; fi
fail() { echo "ERROR: $*" >&2; exit 2; }
badname() { [[ $1 == *$'\n'* || $1 == *\\* || $1 == *$'\t'* || $1 == *'"'* ]]; }

ROWS=$(mktemp); trap 'rm -f "$ROWS"' EXIT   # filas "./ruta<TAB>sha256<TAB>md5"
COMMIT= SOURCE=
if [[ -n $REPO ]]; then
  SOURCE="git"; COMMIT=$(git -C "$REPO" rev-parse --verify -q "$REF^{commit}") || fail "commit '$REF' no encontrado en $REPO"
  FOUND=0
  while IFS= read -r -d '' ent; do
    meta=${ent%%$'\t'*}; path=${ent#*$'\t'}; read -r mode type obj <<<"$meta"
    [[ $type == blob && ($mode == 100644 || $mode == 100755) ]] || fail "entrada no admitida ($mode $type): $path"
    rel=${path#"$SUB"/}; badname "$rel" && fail "nombre de archivo no admitido: $path"
    FOUND=1
    printf './%s\t%s\t%s\n' "$rel" "$(git -C "$REPO" cat-file blob "$obj" | h256)" \
      "$(git -C "$REPO" cat-file blob "$obj" | hmd5)" >> "$ROWS"
  done < <(git -C "$REPO" ls-tree -r -z --full-tree "$COMMIT" -- "$SUB")
  WHERE="$REPO@$COMMIT:$SUB"
else
  SOURCE="dir"; WHERE=$DIR; FOUND=0
  if [[ -d $DIR ]]; then
    FOUND=1
    odd=$(cd "$DIR" && find . -mindepth 1 ! -type f ! -type d -print -quit)
    [[ -z $odd ]] || fail "entrada no regular en $DIR: $odd"
    while IFS= read -r -d '' f; do
      badname "$f" && fail "nombre de archivo no admitido: $f"
      printf '%s\t%s\t%s\n' "$f" "$(h256 < "$DIR/$f")" "$(hmd5 < "$DIR/$f")" >> "$ROWS"
    done < <(cd "$DIR" && find . -type f -print0)
  fi
fi

if ((!FOUND)) && [[ $SOURCE == dir || ! -s $ROWS ]]; then
  TREE=ausente; TMD5=ausente; N=0; RESULT=AUSENTE; CODE=4
else
  sort -t$'\t' -k1,1 -o "$ROWS" "$ROWS"
  TREE=$(awk -F'\t' '{printf "%s  %s\n", $2, $1}' "$ROWS" | h256)
  TMD5=$(awk -F'\t' '{printf "%s  %s\n", $3, $1}' "$ROWS" | hmd5)
  N=$(wc -l < "$ROWS" | tr -d ' ')
  if [[ -z $EXPECT ]]; then RESULT=CALCULADA; CODE=0
  elif [[ $TREE == "$EXPECT" ]]; then RESULT=COINCIDE; CODE=0
  else RESULT=NO_COINCIDE; CODE=3; fi
fi

if ((!QUIET)); then awk -F'\t' '{printf "  %s  %s\n", $2, $1}' "$ROWS"; fi
echo "[$LABEL] $WHERE: $N archivos, sha256 de árbol $TREE (md5 $TMD5)${EXPECT:+, esperado $EXPECT}: $RESULT"
if [[ -n $ENVF ]]; then
  printf 'label=%s\nsource=%s\ncommit=%s\npath=%s\ntree_sha256=%s\ntree_md5=%s\nfiles=%s\nresult=%s\n' \
    "$LABEL" "$SOURCE" "$COMMIT" "$SUB" "$TREE" "$TMD5" "$N" "$RESULT" > "$ENVF"
fi
if [[ -n $JSON ]]; then
  {
    printf '{\n  "label": "%s",\n  "source": "%s",\n  "location": "%s",\n  "commit": "%s",\n' "$LABEL" "$SOURCE" "$WHERE" "$COMMIT"
    printf '  "algorithm": "sha256 de la lista ordenada (LC_ALL=C) de líneas <sha256>  ./<ruta>",\n'
    printf '  "tree_sha256": "%s",\n  "tree_md5": "%s",\n  "files": %s,\n  "expected_tree_sha256": "%s",\n  "result": "%s",\n' \
      "$TREE" "$TMD5" "$N" "$EXPECT" "$RESULT"
    printf '  "manifest": {'
    awk -F'\t' 'BEGIN{s=""} {printf "%s\n    \"%s\": {\"sha256\": \"%s\", \"md5\": \"%s\"}", s, $1, $2, $3; s=","}' "$ROWS"
    printf '\n  }\n}\n'
  } > "$JSON"
fi
exit $CODE

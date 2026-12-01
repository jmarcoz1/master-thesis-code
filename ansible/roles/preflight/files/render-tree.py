#!/usr/bin/env python3
"""Copia árboles de ficheros sustituyendo cadenas literales (host público, rutas de CA, credenciales y kubeconfig).
Uso: render-tree.py --map '{"viejo": "nuevo"}' ORIGEN=DESTINO [...]. Solo reescribe los ficheros que cambian.
Omite __pycache__, .git y ficheros ._* de macOS. No lee ni escribe secretos."""
import json, os, shutil, sys

def main():
    args = sys.argv[1:]
    mapping = json.loads(args[args.index("--map") + 1])
    pairs = [a for i, a in enumerate(args) if "=" in a and args[i - 1] != "--map"]
    for pair in pairs:
        src, dst = pair.split("=", 1)
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
            rel = os.path.relpath(root, src)
            os.makedirs(os.path.join(dst, rel), exist_ok=True)
            for name in files:
                if name.startswith("._"):
                    continue
                s, d = os.path.join(root, name), os.path.join(dst, rel, name)
                data = open(s, "rb").read()
                try:
                    text = data.decode()
                    for old, new in mapping.items():
                        text = text.replace(old, new)
                    data = text.encode()
                except UnicodeDecodeError:
                    pass
                if not os.path.exists(d) or open(d, "rb").read() != data:
                    with open(d, "wb") as f:
                        f.write(data)
                shutil.copymode(s, d)

if __name__ == "__main__":
    main()

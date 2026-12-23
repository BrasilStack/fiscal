"""Valida arquivos XML locais.

    brasilstack-fiscal nota.xml outra.xml

Escreve um resultado JSON por linha. Saída 0: todos válidos; 1: algum não é válido; 2: erro de leitura.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .leitura import Limites
from .validador import validar


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="brasilstack-fiscal", description="Valida XML de NF-e, NFC-e e NFS-e localmente.")
    parser.add_argument("arquivos", nargs="+", type=Path)
    args = parser.parse_args(argv)
    saida = 0
    for arquivo in args.arquivos:
        try:
            with arquivo.open("rb") as entrada:
                conteudo = entrada.read(Limites().bytes + 1)
        except OSError as exc:
            print(f"{arquivo}: {exc.strerror}", file=sys.stderr)
            saida = 2
            continue
        resultado = validar(conteudo)
        print(json.dumps({"arquivo": str(arquivo), **resultado.como_dict()}, ensure_ascii=False))
        if resultado.situacao != "valido":
            saida = max(saida, 1)
    return saida


if __name__ == "__main__":
    raise SystemExit(main())

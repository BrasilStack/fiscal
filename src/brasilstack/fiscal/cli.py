"""Valida arquivos XML locais.

    brasilstack-fiscal nota.xml outra.xml
    brasilstack-fiscal --extrair nota.xml
    brasilstack-fiscal --eventos nota.xml cancelamento.xml

Escreve um resultado JSON por linha; com --eventos, uma única linha para o lote. Saída 0: todos válidos; 1: algum não é válido; 2: erro de leitura.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .eventos import conferir_eventos
from .extrator import LoteRecusado, conferir_lote, extrair
from .leitura import Limites
from .validador import validar


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="brasilstack-fiscal", description="Valida XML de NF-e, NFC-e e NFS-e localmente.")
    parser.add_argument("arquivos", nargs="+", type=Path)
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--extrair", action="store_true", help="inclui os dados de IBS e CBS informados na nota")
    modo.add_argument("--eventos", action="store_true", help="liga cancelamentos e cartas de correção às notas do lote")
    args = parser.parse_args(argv)
    try:
        conferir_lote(a.stat().st_size if a.is_file() else 0 for a in args.arquivos)
    except LoteRecusado as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.eventos:
        return _eventos(args.arquivos)
    saida = 0
    for arquivo in args.arquivos:
        try:
            with arquivo.open("rb") as entrada:
                conteudo = entrada.read(Limites().bytes + 1)
        except OSError as exc:
            print(f"{arquivo}: {exc.strerror}", file=sys.stderr)
            saida = 2
            continue
        resultado = extrair(conteudo) if args.extrair else validar(conteudo)
        print(json.dumps({"arquivo": str(arquivo), **resultado.como_dict()}, ensure_ascii=False))
        situacao = resultado.validacao.situacao if args.extrair else resultado.situacao
        if situacao != "valido" or (args.extrair and resultado.problemas):
            saida = max(saida, 1)
    return saida


def _eventos(arquivos: list[Path]) -> int:
    lidos, conteudos, saida = [], [], 0
    for arquivo in arquivos:
        try:
            with arquivo.open("rb") as entrada:
                conteudos.append(entrada.read(Limites().bytes + 1))
        except OSError as exc:
            print(f"{arquivo}: {exc.strerror}", file=sys.stderr)
            saida = 2
            continue
        lidos.append(str(arquivo))
    resultado = conferir_eventos(conteudos)
    print(json.dumps({"arquivos": lidos, **resultado.como_dict()}, ensure_ascii=False))
    incompleto = (resultado.nao_reconhecidos or any(e.resultado.situacao != "valido" for e in resultado.eventos)
                  or any(n.situacao == "chave_ilegivel" for n in resultado.notas))
    return max(saida, 1 if incompleto else 0)


if __name__ == "__main__":
    raise SystemExit(main())

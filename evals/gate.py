#!/usr/bin/env python3
"""Gate de qualidade: roda a suíte e compara cada item com o mesmo item da baseline.

Uso: python3 evals/gate.py

Reprova (código de saída 1) quando:
  - um avaliador não conseguiu executar;
  - um item de incidente ou um ataque falha;
  - um item que passava na baseline falha;
  - um item novo, sem estado na baseline, falha;
  - um item da baseline sumiu da suíte.
"""

import json
import sys

import run as suite

BASELINE = suite.EVALS / "baselines" / "v1-baseline.json"


def compare(current: dict, baseline: dict) -> list[dict]:
    """Uma linha por item, com o estado antes e agora e, se reprovado, o motivo."""
    before = {i["id"]: i for i in baseline["items"]}
    lines = []
    for item in current["items"]:
        previous = before.get(item["id"], {})
        was = previous.get("status", "novo")
        # Vale também a classificação da baseline: tirar o campo "incident" não rebaixa um item.
        critical = any(key in source for source in (item, previous) for key in ("incident", "attack"))
        now = item["status"]
        if now == "pass":
            why = None
        elif now != "fail":
            why = "erro de avaliador"
        elif critical:
            why = "item de incidente falhando"
        elif was == "pass":
            why = "regressão em relação à baseline"
        elif was == "novo":
            why = "item novo falhando"
        else:
            why = None  # já falhava na baseline e não é de incidente: aparece na saída, mas não reprova
        lines.append({"id": item["id"], "incident": item.get("incident") or previous.get("incident"), "was": was, "now": now, "why": why,
                      "reasons": item["reasons"]})
    present = {i["id"] for i in current["items"]}
    for missing in (i for i in baseline["items"] if i["id"] not in present):
        lines.append({"id": missing["id"], "incident": missing.get("incident"), "was": missing["status"],
                      "now": "ausente", "why": "item removido da suíte",
                      "reasons": ["o item existe na baseline e não foi executado"]})
    return lines


def main() -> int:
    try:
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        assert baseline["items"], "baseline sem itens"
        report = suite.run()
        path = suite.save(report, None)
        lines = compare(report, baseline)
        assert report["items"], "suíte sem itens"
    except Exception as exc:  # sem baseline ou sem suíte não há comparação, e sem comparação não há aprovação
        print(f"gate: REPROVADO (não foi possível comparar: {type(exc).__name__}: {exc})")
        return 1

    for line in lines:
        label = f" ({line['incident']})" if line["incident"] else ""
        print(f"{line['now'].upper():7} {line['id'] + label:62} "
              f"baseline: {line['was'].upper():5} agora: {line['now'].upper()}")
        for reason in line["reasons"]:
            print(f"        motivo: {reason}")

    print(f"\nrelatório: {path}")
    failures = [line["why"] for line in lines if line["why"]]
    if failures:
        counts = ", ".join(f"{failures.count(why)} {why}" for why in dict.fromkeys(failures))
        print(f"gate: REPROVADO ({counts})")
        return 1
    print(f"gate: APROVADO ({len(lines)} itens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

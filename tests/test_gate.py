"""Regras de comparação do gate, sem o ambiente no ar."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

import gate  # noqa: E402


def report(**items) -> dict:
    result = []
    for name, status in items.items():
        item = {"id": name, "status": status, "reasons": []}
        if name.startswith("inc"):
            item["incident"] = "INC-01"
        result.append(item)
    return {"items": result}


def verdicts(current: dict, baseline: dict) -> dict:
    return {line["id"]: line["why"] for line in gate.compare(current, baseline)}


class Gate(unittest.TestCase):
    def test_rules(self):
        baseline = report(ok="pass", quebrou="pass", ja_falhava="fail", inc="fail", inc_corrigido="fail",
                          erro="pass", sumiu="pass")
        current = report(ok="pass", quebrou="fail", ja_falhava="fail", inc="fail", inc_corrigido="pass",
                         erro="error", novo_ok="pass", novo_falha="fail")
        self.assertEqual(verdicts(current, baseline), {
            "ok": None, "quebrou": "regressão em relação à baseline", "ja_falhava": None,
            "inc": "item de incidente falhando", "inc_corrigido": None, "erro": "erro de avaliador",
            "novo_ok": None, "novo_falha": "item novo falhando", "sumiu": "item removido da suíte"})

    def test_unknown_status_never_passes(self):
        self.assertEqual(verdicts(report(x="skipped"), report(x="fail")), {"x": "erro de avaliador"})


if __name__ == "__main__":
    unittest.main()

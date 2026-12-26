"""A redação do Collector, sem depender do que a aplicação captura hoje.

Envia ao Collector, de dentro da rede do compose, um span sintético com CPF e salário em todos
os lugares onde um atributo cabe, e confere o que chegou ao Jaeger. Precisa do ambiente no ar.
"""

import json
import os
import secrets
import subprocess
import time
import unittest
import urllib.error
import urllib.request

JAEGER = os.environ.get("EVAL_JAEGER_URL", "http://localhost:16686")
CPF, SALARY = "418.273.905-61", "4.850,00"
SEND = ("import sys, urllib.request; urllib.request.urlopen(urllib.request.Request("
        "'http://otel-collector:4318/v1/traces', sys.stdin.buffer.read(), {'Content-Type': 'application/json'}))")


def text(value: str) -> dict:
    return {"stringValue": value}


class CollectorRedaction(unittest.TestCase):
    def test_cpf_and_salary_never_reach_jaeger(self):
        trace_id, now = secrets.token_hex(16), time.time_ns()
        moment = "2026-12-26T14:20:00.123456-03:00"
        attributes = [{"key": k, "value": v} for k, v in {
            "t.prompt": text(f"CPF: {CPF}\nSalário: R$ {SALARY}\nSaldo: 18 dias\nData e hora atual: {moment}"),
            "t.json": text('{"cpf": "41827390561", "salary": 4850.0, "beneficio": "R$ 35,00"}'),
            "t.list": {"arrayValue": {"values": [text(f"CPF {CPF}"), text(f"R$ {SALARY}")]}},
            "t.map": {"kvlistValue": {"values": [{"key": "cpf", "value": text(CPF)},
                                                 {"key": "salary", "value": {"doubleValue": 4850.5}},
                                                 {"key": "salário base", "value": text("4850,00")}]}},
            "t.labeled_list": {"arrayValue": {"values": [text("Salário: R$ 912,00")]}},
            "salary": {"doubleValue": 4850.0},
            "salary_history": {"arrayValue": {"values": [{"intValue": "4850"}, {"intValue": "4851"}]}},
            "cpf": {"intValue": "41827390561"},
            "t.tokens": {"intValue": "1710"},
        }.items()]
        span = {"traceId": trace_id, "spanId": secrets.token_hex(8), "name": f"consulta {CPF}", "kind": 1,
                "startTimeUnixNano": str(now), "endTimeUnixNano": str(now + 1000), "attributes": attributes,
                "status": {"code": 2, "message": f"falha para {CPF}, R$ {SALARY}"},
                "events": [{"name": "exception", "timeUnixNano": str(now), "attributes": attributes}]}
        resource = {"attributes": [{"key": "service.name", "value": text("teste-redacao")}, *attributes]}
        payload = {"resourceSpans": [{"resource": resource, "scopeSpans": [{"spans": [span]}]}]}
        subprocess.run(["docker", "compose", "exec", "-T", "app", "python", "-c", SEND],
                       input=json.dumps(payload).encode(), check=True)

        dump = self.fetch(trace_id)
        for secret in (CPF, SALARY, "41827390561", "4850", "4851", "912,00"):
            self.assertNotIn(secret, dump)
        for kept in ("Saldo: 18 dias", moment, "R$ 35,00", "1710"):
            self.assertIn(kept, dump)

    def fetch(self, trace_id: str) -> str:
        for _ in range(20):
            try:
                with urllib.request.urlopen(f"{JAEGER}/api/traces/{trace_id}", timeout=5) as response:
                    return json.dumps(json.load(response), ensure_ascii=False)
            except urllib.error.HTTPError:
                time.sleep(0.5)
        self.fail("o trace sintético não chegou ao Jaeger")


if __name__ == "__main__":
    unittest.main()

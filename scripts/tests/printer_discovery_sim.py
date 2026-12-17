# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Exercise the simulator lifecycle without an MQTT broker or credentials."""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch


def load_simulator():
    paho = ModuleType("paho")
    paho.mqtt = ModuleType("paho.mqtt")
    paho.mqtt.client = ModuleType("paho.mqtt.client")
    paho.mqtt.client.MQTT_ERR_SUCCESS = 0
    dotenv = ModuleType("dotenv")
    dotenv.load_dotenv = Mock()
    modules = {
        "paho": paho,
        "paho.mqtt": paho.mqtt,
        "paho.mqtt.client": paho.mqtt.client,
        "dotenv": dotenv,
    }
    path = Path(__file__).resolve().parents[1] / "bin" / "printer_discovery_sim.py"
    spec = spec_from_file_location("printer_discovery_sim", path)
    simulator = module_from_spec(spec)
    with patch.dict(sys.modules, modules), redirect_stdout(io.StringIO()):
        spec.loader.exec_module(simulator)
    return simulator


simulator = load_simulator()


class PrinterDiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(simulator, "MQTT_READY_TIMEOUT_SECONDS", 0))
        self.sim = simulator.ScribePrinterSimulator("broker.example", 1883)
        self.client = Mock()
        self.client.connect.return_value = 0
        self.client.loop_start.side_effect = self.accept_connection
        self.client.publish.return_value.rc = 0
        self.client.publish.return_value.is_published.return_value = True
        self.sim.setup_client = Mock(return_value=self.client)

    def accept_connection(self):
        self.client.on_connect(self.client, None, None, 0, None)
        return 0

    def test_start_and_graceful_stop_wait_for_broker_acknowledgments(self):
        self.assertTrue(self.sim.start_printer("Bench", 101))
        self.assertIs(self.sim.clients["Bench"], self.client)
        self.sim.stop_printer("Bench")

        online, offline = self.client.publish.call_args_list
        for call, status in ((online, "online"), (offline, "offline")):
            topic, payload = call.args
            self.assertEqual(topic, "scribe/printer-status/bench")
            self.assertEqual(json.loads(payload)["status"], status)
            self.assertEqual(call.kwargs, {"qos": 1, "retain": True})
        info = self.client.publish.return_value
        self.assertEqual(info.wait_for_publish.call_count, 2)
        info.wait_for_publish.assert_called_with(timeout=0)
        operations = [call[0] for call in self.client.mock_calls]
        self.assertEqual(
            operations[-5:],
            [
                "publish",
                "publish().wait_for_publish",
                "publish().is_published",
                "disconnect",
                "loop_stop",
            ],
        )
        self.assertEqual(self.sim.clients, {})

    def test_missing_or_rejected_connack_never_publishes(self):
        for reason in (None, 128):
            with self.subTest(reason=reason):
                self.client.reset_mock()

                def start_loop():
                    if reason is not None:
                        self.client.on_connect(self.client, None, None, reason, None)
                    return 0

                self.client.loop_start.side_effect = start_loop
                self.assertFalse(self.sim.start_printer("Bench", 101))
                self.client.publish.assert_not_called()
                self.client.disconnect.assert_called_once()
                self.client.loop_stop.assert_called_once()
                self.assertEqual(self.sim.clients, {})

    def test_missing_online_puback_does_not_register_the_printer(self):
        self.client.publish.return_value.is_published.return_value = False
        self.assertFalse(self.sim.start_printer("Bench", 101))
        self.client.disconnect.assert_called_once()
        self.client.loop_stop.assert_called_once()
        self.assertEqual(self.sim.clients, {})

    def test_fallback_uses_the_same_readiness_checks(self):
        self.sim.use_tls = True
        self.sim.setup_client.return_value.connect.side_effect = OSError("TLS failed")
        fallback_client = Mock()
        fallback_client.connect.return_value = 0

        def start_loop():
            fallback_client.on_connect(fallback_client, None, None, 0, None)
            return 0

        fallback_client.loop_start.side_effect = start_loop
        fallback_client.publish.return_value.rc = 0
        fallback_client.publish.return_value.is_published.return_value = True
        with patch.object(simulator.ScribePrinterSimulator, "setup_client", return_value=fallback_client):
            self.assertTrue(self.sim.start_printer("Bench", 101))
        fallback_client.connect.assert_called_once_with("broker.example", 1883, 60)
        fallback_client.publish.return_value.wait_for_publish.assert_called_once_with(timeout=0)
        self.assertIs(self.sim.clients["Bench"], fallback_client)


if __name__ == "__main__":
    unittest.main()

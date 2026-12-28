"""Deterministic unit tests for the virtual ESP32 and HC-SR04 sensor layer."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
import unittest

from simulator import (
    DistanceReading,
    DistanceSensor,
    SensorStatus,
    VirtualESP32Node,
    VirtualHCSR04Sensor,
    VirtualSensorConfig,
)


class TestVirtualSensorConfig(unittest.TestCase):
    def test_default_configuration_values(self) -> None:
        cfg = VirtualSensorConfig()
        self.assertEqual(cfg.bin_id, "BIN-001")
        self.assertEqual(cfg.device_id, "V-ESP32-BIN-001")
        self.assertEqual(cfg.source, "virtual_esp32_hcsr04")
        self.assertEqual(cfg.bin_depth_cm, 100.0)
        self.assertEqual(cfg.min_distance_cm, 2.0)
        self.assertEqual(cfg.max_distance_cm, 400.0)
        self.assertEqual(cfg.sampling_interval_s, 5.0)
        self.assertTrue(cfg.noise_enabled)
        self.assertEqual(cfg.noise_std_dev_cm, 0.5)
        self.assertEqual(cfg.invalid_reading_probability, 0.0)
        self.assertIsNone(cfg.seed)

    def test_configuration_is_immutable(self) -> None:
        cfg = VirtualSensorConfig()
        with self.assertRaises(FrozenInstanceError):
            cfg.bin_depth_cm = 50.0  # type: ignore[misc]

    def test_invalid_configuration_rejection(self) -> None:
        cases = [
            {"bin_id": ""},
            {"device_id": "   "},
            {"source": ""},
            {"bin_depth_cm": 0.0},
            {"bin_depth_cm": -10.0},
            {"min_distance_cm": 0.0},
            {"max_distance_cm": -5.0},
            {"min_distance_cm": 50.0, "max_distance_cm": 50.0},
            {"min_distance_cm": 60.0, "max_distance_cm": 50.0},
            {"sampling_interval_s": 0.0},
            {"noise_std_dev_cm": -0.1},
            {"invalid_reading_probability": -0.01},
            {"invalid_reading_probability": 1.01},
            {"seed": True},
        ]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    VirtualSensorConfig(**kwargs)


class TestDistanceReadingConsistency(unittest.TestCase):
    def test_valid_reading_requires_ok_status_and_numeric_distance(self) -> None:
        now = datetime.now(timezone.utc)
        with self.assertRaises(ValueError):
            DistanceReading("BIN-001", "V-ESP32", "virtual_esp32_hcsr04", now, 10.0, True, SensorStatus.TIMEOUT)
        with self.assertRaises(ValueError):
            DistanceReading("BIN-001", "V-ESP32", "virtual_esp32_hcsr04", now, None, True, SensorStatus.OK)

    def test_invalid_reading_rejects_ok_status_and_requires_error_message(self) -> None:
        now = datetime.now(timezone.utc)
        with self.assertRaises(ValueError):
            DistanceReading("BIN-001", "V-ESP32", "virtual_esp32_hcsr04", now, None, False, SensorStatus.OK, "err")
        with self.assertRaises(ValueError):
            DistanceReading("BIN-001", "V-ESP32", "virtual_esp32_hcsr04", now, None, False, SensorStatus.TIMEOUT, "")

    def test_naive_timestamp_rejected(self) -> None:
        naive = datetime(2026, 12, 29, 12, 0, 0)
        with self.assertRaises(ValueError):
            DistanceReading("BIN-001", "V-ESP32", "virtual_esp32_hcsr04", naive, 50.0, True, SensorStatus.OK)


class TestVirtualHCSR04Sensor(unittest.TestCase):
    def test_valid_readings_across_fill_scenarios(self) -> None:
        cfg = VirtualSensorConfig(noise_enabled=False)
        sensor = VirtualHCSR04Sensor(cfg)
        for target in (100.0, 58.0, 22.0, 10.0):
            with self.subTest(target=target):
                sensor.set_target_distance(target)
                reading = sensor.read_distance()
                self.assertTrue(reading.is_valid)
                self.assertIs(reading.status, SensorStatus.OK)
                self.assertEqual(reading.distance_cm, target)
                self.assertIsNone(reading.error_message)

    def test_min_and_max_boundaries_are_valid(self) -> None:
        cfg = VirtualSensorConfig(noise_enabled=False, min_distance_cm=2.0, max_distance_cm=400.0)
        sensor = VirtualHCSR04Sensor(cfg)
        for boundary in (2.0, 400.0):
            with self.subTest(boundary=boundary):
                sensor.set_target_distance(boundary)
                reading = sensor.read_distance()
                self.assertTrue(reading.is_valid)
                self.assertIs(reading.status, SensorStatus.OK)
                self.assertEqual(reading.distance_cm, boundary)

    def test_out_of_range_low_and_high_are_not_clamped(self) -> None:
        cfg = VirtualSensorConfig(noise_enabled=False, min_distance_cm=2.0, max_distance_cm=400.0)
        sensor = VirtualHCSR04Sensor(cfg)
        for bad_distance in (1.5, 405.0):
            with self.subTest(bad_distance=bad_distance):
                sensor.set_target_distance(bad_distance)
                reading = sensor.read_distance()
                self.assertFalse(reading.is_valid)
                self.assertIs(reading.status, SensorStatus.OUT_OF_RANGE)
                self.assertEqual(reading.distance_cm, bad_distance)
                self.assertIsNotNone(reading.error_message)

    def test_noise_enabled_vs_disabled(self) -> None:
        clean_sensor = VirtualHCSR04Sensor(VirtualSensorConfig(noise_enabled=False, seed=42), 50.0)
        noisy_sensor = VirtualHCSR04Sensor(VirtualSensorConfig(noise_enabled=True, noise_std_dev_cm=1.0, seed=42), 50.0)

        clean_readings = [clean_sensor.read_distance().distance_cm for _ in range(5)]
        noisy_readings = [noisy_sensor.read_distance().distance_cm for _ in range(5)]

        self.assertTrue(all(v == 50.0 for v in clean_readings))
        self.assertTrue(any(v != 50.0 for v in noisy_readings))

    def test_reproducible_readings_with_fixed_seed(self) -> None:
        cfg = VirtualSensorConfig(noise_enabled=True, noise_std_dev_cm=0.5, seed=12345)
        s1 = VirtualHCSR04Sensor(cfg, initial_distance_cm=45.0)
        s2 = VirtualHCSR04Sensor(cfg, initial_distance_cm=45.0)
        seq1 = [s1.read_distance().distance_cm for _ in range(10)]
        seq2 = [s2.read_distance().distance_cm for _ in range(10)]
        self.assertEqual(seq1, seq2)

    def test_target_distance_update_models_changing_level(self) -> None:
        sensor = VirtualHCSR04Sensor(VirtualSensorConfig(noise_enabled=False), initial_distance_cm=95.0)
        self.assertEqual(sensor.read_distance().distance_cm, 95.0)
        sensor.set_target_distance(30.0)
        self.assertEqual(sensor.read_distance().distance_cm, 30.0)
        sensor.set_target_distance(98.0)
        self.assertEqual(sensor.read_distance().distance_cm, 98.0)

    def test_invalid_reading_probability_one_always_fails(self) -> None:
        cfg = VirtualSensorConfig(invalid_reading_probability=1.0, seed=7)
        sensor = VirtualHCSR04Sensor(cfg)
        for _ in range(10):
            reading = sensor.read_distance()
            self.assertFalse(reading.is_valid)
            self.assertIsNone(reading.distance_cm)
            self.assertIn(
                reading.status,
                {SensorStatus.TIMEOUT, SensorStatus.SENSOR_UNAVAILABLE, SensorStatus.HARDWARE_ERROR},
            )
            self.assertIsNotNone(reading.error_message)

    def test_each_simulated_error_status(self) -> None:
        sensor = VirtualHCSR04Sensor(VirtualSensorConfig(noise_enabled=False))
        for status in (
            SensorStatus.TIMEOUT,
            SensorStatus.SENSOR_UNAVAILABLE,
            SensorStatus.HARDWARE_ERROR,
        ):
            with self.subTest(status=status):
                sensor.set_failure_mode(status)
                reading = sensor.read_distance()
                self.assertFalse(reading.is_valid)
                self.assertIs(reading.status, status)
                self.assertIsNone(reading.distance_cm)
                self.assertIsNotNone(reading.error_message)

        sensor.set_failure_mode(None)
        recovered = sensor.read_distance()
        self.assertTrue(recovered.is_valid)
        self.assertIs(recovered.status, SensorStatus.OK)

    def test_timestamp_is_timezone_aware_utc(self) -> None:
        sensor = VirtualHCSR04Sensor(VirtualSensorConfig(noise_enabled=False))
        reading = sensor.read_distance()
        self.assertIsNotNone(reading.timestamp_utc.tzinfo)
        self.assertEqual(reading.timestamp_utc.utcoffset(), timedelta(0))

    def test_protocol_compatibility(self) -> None:
        sensor = VirtualHCSR04Sensor()
        self.assertIsInstance(sensor, DistanceSensor)

        class StubPhysicalAdapter:
            def read_distance(self) -> DistanceReading:
                return DistanceReading(
                    bin_id="BIN-HW",
                    device_id="ESP32-HW",
                    source="esp32_hcsr04",
                    timestamp_utc=datetime.now(timezone.utc),
                    distance_cm=25.0,
                    is_valid=True,
                    status=SensorStatus.OK,
                )

        self.assertIsInstance(StubPhysicalAdapter(), DistanceSensor)


class TestVirtualESP32Node(unittest.TestCase):
    def test_multiple_sensors_managed_by_one_node(self) -> None:
        node = VirtualESP32Node(device_id="V-ESP32-CLUSTER-01")
        s1 = VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-001", device_id="V-ESP32-CLUSTER-01", noise_enabled=False), 80.0)
        s2 = VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-002", device_id="V-ESP32-CLUSTER-01", noise_enabled=False), 12.0)

        node.register_sensor("BIN-001", s1)
        node.register_sensor("BIN-002", s2)

        self.assertEqual(node.registered_bins, ("BIN-001", "BIN-002"))
        self.assertEqual(node.get_reading("BIN-001").distance_cm, 80.0)
        self.assertEqual(node.get_reading("BIN-002").distance_cm, 12.0)

        all_readings = node.read_all()
        self.assertEqual(set(all_readings.keys()), {"BIN-001", "BIN-002"})
        self.assertTrue(all(r.is_valid for r in all_readings.values()))

    def test_duplicate_bin_registration_rejected(self) -> None:
        node = VirtualESP32Node(device_id="V-ESP32-01")
        sensor = VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-001"))
        node.register_sensor("BIN-001", sensor)
        with self.assertRaises(ValueError):
            node.register_sensor("BIN-001", sensor)

    def test_unknown_bin_id_raises_key_error(self) -> None:
        node = VirtualESP32Node(device_id="V-ESP32-01")
        with self.assertRaises(KeyError):
            node.get_reading("BIN-999")


if __name__ == "__main__":
    unittest.main()

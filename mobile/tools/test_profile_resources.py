import unittest

from profile_resources import distribution, process_ticks, summarize


class ResourceProfileTests(unittest.TestCase):
    def test_stat_command_can_contain_spaces_and_parentheses(self):
        fields = ["S"] + ["0"] * 21
        fields[11], fields[12], fields[19] = "123", "45", "9876"
        self.assertEqual(process_ticks("52 (voice worker (test)) " + " ".join(fields)), (168, 9876))

    def test_cpu_is_time_weighted_not_average_of_percentages(self):
        rows = []
        for uptime, ticks in [(10, 0), (11, 100), (20, 2800)]:
            rows.append({"phase": "live", "uptime_s": uptime, "cpu_ticks": ticks,
                         "clock_ticks": 100, "start_ticks": 1, "rss_kib": 1024,
                         "battery_c": 35, "battery_level": 50, "cpu_sensor_max_c": 60})
        result = summarize(rows)["live"]
        self.assertEqual(result["cpu_percent_one_core_100_time_weighted"], 280)
        self.assertEqual(result["cpu_percent_eight_cores_100_time_weighted"], 35)

    def test_process_restart_rejected(self):
        rows = [{"phase": "live", "uptime_s": i, "start_ticks": i} for i in [1, 2]]
        with self.assertRaises(RuntimeError):
            summarize(rows)

    def test_missing_optional_samples(self):
        self.assertIsNone(distribution([None]))
        self.assertEqual(distribution([None, 2, 4])["mean"], 3)

    def test_single_sample_phase_has_no_cpu_estimate(self):
        row = {"phase": "live", "uptime_s": 10, "cpu_ticks": 100,
               "clock_ticks": 100, "start_ticks": 1, "rss_kib": 1024,
               "battery_c": 35, "battery_level": 1, "cpu_sensor_max_c": 60}
        self.assertIsNone(summarize([row])["live"]["cpu_percent_one_core_100_time_weighted"])


if __name__ == "__main__":
    unittest.main()

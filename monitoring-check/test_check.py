import contextlib, copy, io, json, os, unittest
from unittest.mock import patch
import check

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

def load(name):
	with open(os.path.join(FIXTURES, name)) as fixture:
		return fixture.read()

STATUS = json.loads(load("status.json"))
EXPECTED = check.systems_with_info(load("systems.yaml"))

def status_without(should_remove):
	"""The saved response, minus the checks for which should_remove(name, check) is true."""
	status = copy.deepcopy(STATUS)
	for system in status["systems"].values():
		system["checks"] = {name: details for name, details in system["checks"].items() if not should_remove(name, details)}
	return status

class TestFindProblems(unittest.TestCase):
	def test_saved_response_has_no_problems(self):
		self.assertEqual(check.find_problems(STATUS, EXPECTED), [])

	def test_systems_missing(self):
		self.assertEqual(len(EXPECTED), 33)
		status = copy.deepcopy(STATUS)
		for system in EXPECTED[:3]:
			del status["systems"][system]
		self.assertEqual(check.find_problems(status, EXPECTED), [], "allows for a few new systems")
		del status["systems"][EXPECTED[3]]
		self.assertEqual(check.find_problems(status, EXPECTED), ["4 of the 33 systems in lucos_configy with an `/_info` endpoint have no `fetch-info` check"])
		self.assertEqual(check.find_problems(status, []), [], "skipped if the list from configy isn't known")

	def test_no_circleci_checks(self):
		status = status_without(lambda name, details: name == "circleci")
		self.assertEqual(check.find_problems(status, EXPECTED), ["There are no `circleci` checks"])

	def test_no_scheduled_job_checks(self):
		status = status_without(lambda name, details: "scheduled job" in details["techDetail"])
		self.assertEqual(check.find_problems(status, EXPECTED), ["There are no scheduled job checks"])

	def test_most_fetch_info_checks_unhealthy(self):
		status = copy.deepcopy(STATUS)
		info_checks = [system["checks"]["fetch-info"] for system in status["systems"].values() if "fetch-info" in system["checks"]]
		half = len(info_checks) // 2
		for details in info_checks[:half]:
			details["status"] = "failing"
		self.assertEqual(check.find_problems(status, EXPECTED), [])
		for details in info_checks[half:half + 1]:
			details["status"] = "unknown"
		self.assertEqual(check.find_problems(status, EXPECTED), ["{} of the {} `fetch-info` checks aren't healthy".format(half + 1, len(info_checks))])

	def test_no_systems_at_all(self):
		self.assertEqual(len(check.find_problems({"systems": {}}, [])), 3)

class TestCheckMonitoring(unittest.TestCase):
	def check(self, status, configy=load("systems.yaml")):
		def fetch(url):
			response = configy if url == check.CONFIGY_URL else status
			if isinstance(response, Exception):
				raise response
			return response
		with patch("check.fetch", side_effect=fetch), contextlib.redirect_stderr(io.StringIO()):
			return check.check_monitoring()

	def test_ok(self):
		self.assertEqual(self.check(load("status.json")), [])

	def test_monitoring_unreachable(self):
		self.assertIn("timed out", self.check(TimeoutError("timed out"))[0])

	def test_invalid_json(self):
		self.assertIn("Can't get valid JSON", self.check("<html>")[0])

	def test_unexpected_json(self):
		for status in ["[]", "null", "{}", '{"systems": []}', '{"systems": {"a": {"checks": {"fetch-info": {}}}}}']:
			self.assertIn("isn't in the expected format", self.check(status)[0], status)

	def test_configy_unreachable_still_applies_other_rules(self):
		self.assertEqual(self.check(load("status.json"), configy=OSError("down")), [])
		self.assertEqual(len(self.check('{"systems": {}}', configy=OSError("down"))), 3)

class TestRetries(unittest.TestCase):
	def run_main(self, results):
		with patch("check.check_monitoring", side_effect=results), patch("time.sleep") as sleep, contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()) as output:
			try:
				check.main()
				code = 0
			except SystemExit as error:
				code = error.code
		return code, output.getvalue(), sleep.call_count

	def test_recovers_during_retries(self):
		self.assertEqual(self.run_main([["a"], ["a"], []]), (0, "", 2))

	def test_every_attempt_fails(self):
		self.assertEqual(self.run_main([["a"], ["a"], ["b", "c"]]), (1, "- b\n- c\n", 2))

if __name__ == "__main__":
	unittest.main()

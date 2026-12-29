import os, subprocess, tempfile, unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check-and-alert.sh")

# Stand-ins for the real commands.  gh logs its arguments, and lists $OPEN_ISSUE as the open issue
FAKE_GH = """#!/bin/bash
[ "$GH_FAILS" = true ] && exit 1
if [[ "$2" == *"?state=open"* ]]; then echo "$OPEN_ISSUE"; else echo "$*" >> "$GH_LOG"; fi
"""
FAKE_PYTHON = """#!/bin/bash
[ "$PROBLEM" = "" ] && exit 0
echo "$PROBLEM"; exit 1
"""

class TestCheckAndAlert(unittest.TestCase):
	def run_script(self, **env):
		with tempfile.TemporaryDirectory() as directory:
			for name, content in {"gh": FAKE_GH, "python3": FAKE_PYTHON}.items():
				path = os.path.join(directory, name)
				with open(path, "w") as file:
					file.write(content)
				os.chmod(path, 0o755)
			log = os.path.join(directory, "log")
			open(log, "w").close()
			result = subprocess.run(["bash", SCRIPT], capture_output=True, env={
				"PATH": directory + ":" + os.environ["PATH"], "GH_LOG": log, "ISSUES": "repos/lucas42/example/issues", "RUN_URL": "https://example.com/run", **env,
			})
			with open(log) as file:
				return result.returncode, file.read()

	def test_passing_does_nothing(self):
		self.assertEqual(self.run_script(), (0, ""))

	def test_failing_opens_an_issue_with_the_problem(self):
		status, calls = self.run_script(PROBLEM="- It's down")
		self.assertEqual(status, 0)
		self.assertIn("api repos/lucas42/example/issues --jq .html_url", calls)
		self.assertIn("assignees[]=lucas42", calls)
		self.assertIn("- It's down", calls)

	def test_forced_failure_opens_an_issue(self):
		self.assertIn("This is a test", self.run_script(FORCE_FAILURE="true")[1])

	def test_failing_again_does_not_open_a_second_issue(self):
		self.assertEqual(self.run_script(PROBLEM="- It's down", OPEN_ISSUE="12"), (0, ""))

	def test_passing_again_closes_the_issue(self):
		status, calls = self.run_script(OPEN_ISSUE="12")
		self.assertEqual(status, 0)
		self.assertIn("issues/12/comments", calls)
		self.assertIn("issues/12 --method PATCH --silent -f state=closed", calls)

	def test_fails_if_github_does(self):
		self.assertEqual(self.run_script(PROBLEM="- It's down", GH_FAILS="true"), (1, ""))

if __name__ == "__main__":
	unittest.main()

"""Checks from outside avalon that lucos_monitoring is up and still has its checks.  See README.md."""
import http.client, json, re, sys, time, urllib.request

STATUS_URL = "https://monitoring.l42.eu/api/status"
CONFIGY_URL = "https://raw.githubusercontent.com/lucas42/lucos_configy/main/config/systems.yaml"
ATTEMPTS = 3
RETRY_DELAY_SECONDS = 180

def fetch(url):
	request = urllib.request.Request(url, headers={"User-Agent": "lucos"})
	with urllib.request.urlopen(request, timeout=10) as response:
		if response.status != 200:
			raise ValueError("HTTP status " + str(response.status))
		return response.read().decode("utf-8")

def systems_with_info(yaml):
	"""The names of the systems with both a domain and an http_port.  Avoids needing a YAML library."""
	fields = {}
	system = None
	for line in yaml.splitlines():
		if match := re.match(r"([\w.-]+):", line):
			system = match[1]
			fields[system] = set()
		elif system and (match := re.match(r" +(domain|http_port): *\S", line)):
			fields[system].add(match[1])
	return [name for name, found in fields.items() if len(found) == 2]

def find_problems(status, expected_systems):
	"""expected_systems should be empty if it isn't known."""
	checks = [(system, name, check) for system, details in status["systems"].items() for name, check in details.get("checks", {}).items()]
	info_checks = {system: check for system, name, check in checks if name == "fetch-info"}
	problems = []

	missing = [system for system in expected_systems if system not in info_checks]
	if len(missing) > len(expected_systems) * 0.1:
		problems.append("{} of the {} systems in lucos_configy with an `/_info` endpoint have no `fetch-info` check".format(len(missing), len(expected_systems)))

	if not any(name == "circleci" for _, name, _ in checks):
		problems.append("There are no `circleci` checks")
	if not any("scheduled job" in check.get("techDetail", "") for _, _, check in checks):
		problems.append("There are no scheduled job checks")

	unhealthy = [system for system, check in info_checks.items() if check["status"] != "healthy"]
	if not info_checks:
		problems.append("There are no `fetch-info` checks")
	elif len(unhealthy) > len(info_checks) / 2:
		problems.append("{} of the {} `fetch-info` checks aren't healthy".format(len(unhealthy), len(info_checks)))
	return problems

def check_monitoring():
	try:
		expected_systems = systems_with_info(fetch(CONFIGY_URL))
	except (OSError, http.client.HTTPException, ValueError) as error:
		print("Can't read the systems in lucos_configy: " + str(error), file=sys.stderr)
		expected_systems = []
	if not expected_systems:
		print("Not checking for missing systems, as the list from lucos_configy is empty", file=sys.stderr)
	try:
		status = json.loads(fetch(STATUS_URL))
	except (OSError, http.client.HTTPException, ValueError) as error:
		return ["Can't get valid JSON from {}: {}".format(STATUS_URL, error)]
	try:
		return find_problems(status, expected_systems)
	except (AttributeError, KeyError, TypeError):
		return ["The JSON from {} isn't in the expected format".format(STATUS_URL)]

def main():
	"""Exits with 1, and prints the problems, if every attempt found some."""
	for attempt in range(1, ATTEMPTS + 1):
		problems = check_monitoring()
		print("Attempt {}: {}".format(attempt, "; ".join(problems) or "OK"), file=sys.stderr)
		if not problems:
			return
		if attempt < ATTEMPTS:
			time.sleep(RETRY_DELAY_SECONDS)
	print("\n".join("- " + problem for problem in problems))
	sys.exit(1)

if __name__ == "__main__":
	main()

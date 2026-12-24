"""The private-text scan: rules built from parsed settings, applied to text.

It takes values and returns values: the shell reads the files, parses them and prints. A refusal
is a ValueError whose text is one line naming the fix. It names a rule by its position, never by
anything the settings hold, so that no private pattern or word reaches a message.

A built rule is `(name, reason, pattern, allowed)`. A pattern rule has a compiled `pattern` and
`allowed` is None. An email rule has `pattern` None and `allowed` holds three lists: addresses,
domains and local parts that pass.

Interface.

  section(settings)        (rules_file, rules, skip) from the parsed settings
  file_rules(data)         the rules of a parsed rules file
  build(rules)             the built rules
  build_skips(skip, built) {repository: names not run}
  skipped(skips, repo)     the names `repo` switches off, or None for a name the settings lack
  line_hits(line, rule)    whether one rule matches one line
  scan(text, rules, skip)  [(line number, rule name)], the settings' rules before the credential ones
  exit_code(hits, unread)  1 if any hit, else 3 if any file was not scanned, else 0
"""

import re

from reed.core import credscan

EMAIL_BODY = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
# The lookbehind lets a match start only at the beginning of a run of local-part characters;
# without it every character of a long word is a start and the scan is quadratic. It would also
# miss an address glued to an allowed one, so after an allowed match a match is tried at exactly
# its end, without the lookbehind (EMAIL_AT). Each try covers text no other try covers.
EMAIL = re.compile(r"(?<![\w.+-])" + EMAIL_BODY, re.I)
EMAIL_AT = re.compile(EMAIL_BODY, re.I)
# Reserved by RFC 2606 and 6761: no real mailbox is at these names or under them.
RESERVED_DOMAINS = ("example.com", "example.net", "example.org", "example", "invalid", "test")

SECTION_KEYS = ("rules_file", "rules", "skip")
PATTERN_KEYS = ("name", "reason", "pattern")
ALLOWED_KEYS = ("allowed_addresses", "allowed_domains", "allowed_local_parts")
EMAIL_KEYS = ("name", "reason", "kind") + ALLOWED_KEYS


def _strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def section(settings):
    """`(rules_file, rules, skip)`; exactly one of `rules_file` and `rules` is not None."""
    table = settings.get("private-scan")
    if not isinstance(table, dict):
        raise ValueError("it has no [private-scan] table; add one")
    if any(key not in SECTION_KEYS for key in table):
        raise ValueError("[private-scan] has an unknown key; keep only rules_file or rules, and skip")
    if ("rules_file" in table) == ("rules" in table):
        raise ValueError("[private-scan] needs exactly one of rules_file and [[private-scan.rules]]; keep one")
    rules_file = table.get("rules_file")
    if "rules_file" in table:
        if not isinstance(rules_file, str):
            raise ValueError("rules_file is not a string; give the rules file's path")
        if rules_file.startswith("/"):
            raise ValueError("rules_file is an absolute path; give it from the settings file's folder")
    return rules_file, table.get("rules"), table.get("skip", {})


def file_rules(data):
    """The `rules` of a parsed rules file, which holds nothing else."""
    if any(key != "rules" for key in data):
        raise ValueError("it has a top-level key other than rules; keep only [[rules]]")
    return data.get("rules", [])


def _rule(number, rule):
    if "kind" in rule:
        if rule["kind"] != "email":
            raise ValueError(f'rule {number} has an unknown kind; use kind = "email" or give a pattern')
        keys = EMAIL_KEYS
    else:
        keys = PATTERN_KEYS
    if set(rule) != set(keys):
        raise ValueError(f"rule {number} must have exactly these keys: {', '.join(keys)}; add or remove keys")
    name, reason = rule["name"], rule["reason"]
    if not isinstance(name, str) or not isinstance(reason, str):
        raise ValueError(f"rule {number}: name and reason must be strings; quote them")
    if "kind" in rule:
        if not all(_strings(rule[key]) for key in ALLOWED_KEYS):
            raise ValueError(f"rule {number}: {', '.join(ALLOWED_KEYS)} must be lists of strings; fix them")
        allowed = tuple([item.lower() for item in rule[key]] for key in ALLOWED_KEYS)
        return name, reason, None, allowed
    if not isinstance(rule["pattern"], str):
        raise ValueError(f"rule {number}: pattern must be a string; quote it")
    try:
        pattern = re.compile(rule["pattern"], re.I)
    except Exception:
        raise ValueError(f"rule {number}: its pattern does not compile; fix the pattern") from None
    return name, reason, pattern, None


def build(rules):
    """The built rules, in the order given, from the parsed rules."""
    if not isinstance(rules, list) or not all(isinstance(rule, dict) for rule in rules):
        raise ValueError("rules is not an array of tables; write each rule as its own [[...rules]] table")
    if not rules:
        raise ValueError("there are no rules; add at least one")
    credential_names = [name for name, _, _ in credscan.CRED_RULES] + [credscan.ASSIGN_NAME]
    built, names = [], []
    for number, rule in enumerate(rules, 1):
        built.append(_rule(number, rule))
        name = built[-1][0]
        if name in names:
            raise ValueError(f"rule {number} repeats an earlier rule's name; give each rule its own")
        if name in credential_names:
            raise ValueError(f"rule {number} has a credential rule's name; rename it")
        names.append(name)
    return built


def build_skips(skip, rules):
    """`{repository: names not run}` from the parsed skip table and the built rules."""
    if not isinstance(skip, dict) or not all(_strings(value) for value in skip.values()):
        raise ValueError("[private-scan.skip] is not a table of lists of rule names; write NAME = [\"rule\"]")
    names = [rule[0] for rule in rules]
    if any(name not in names for value in skip.values() for name in value):
        raise ValueError("[private-scan.skip] names a rule that is not one of these rules; name only rules listed")
    return {repo: tuple(value) for repo, value in skip.items()}


def skipped(skips, repo):
    """The rule names not run for `repo` (none for no `repo`), or None for an unlisted `repo`."""
    return () if repo is None else skips.get(repo)


def _email_allowed(address, allowed):
    addresses, domains, local_parts = allowed
    lower = address.lower()
    if (lower in addresses or any(lower.endswith("@" + domain) for domain in domains)
            or any(lower.startswith(local + "@") for local in local_parts)):
        return True
    local, _, domain = lower.rpartition("@")
    for reserved in RESERVED_DOMAINS:
        if domain == reserved:
            return True
        if domain.endswith("." + reserved):
            rest = domain[:-len(reserved) - 1]
            # Reserved for the whole domain only: a dotted rest is judged on its own.
            return "." not in rest or _email_allowed(local + "@" + rest, allowed)
    return False


def line_hits(line, rule):
    """Whether one built rule matches one line."""
    _, _, pattern, allowed = rule
    if pattern is not None:
        return pattern.search(line) is not None
    position = 0
    while True:
        match = EMAIL.search(line, position)
        if match is None:
            return False
        while match is not None:
            if not _email_allowed(match.group(0), allowed):
                return True
            position = match.end()
            match = EMAIL_AT.match(line, position)


def scan(text, rules, skip=()):
    """`[(line number, rule name)]`, one per line and rule; `skip` names rules not run."""
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        for rule in rules:
            if rule[0] not in skip and line_hits(line, rule):
                hits.append((number, rule[0]))
        for name in credscan.scan_line(line):
            hits.append((number, name))
    return hits


def exit_code(hit_count, unreadable_count):
    """1 if any hit, else 3 if any file was not scanned, else 0."""
    if hit_count:
        return 1
    return 3 if unreadable_count else 0

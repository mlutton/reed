"""Credential lines that the scan must flag, and lines it must not.

Every value is built at run time, so no file holds a token-shaped literal.

HITS is a list of (rule, line, value): the rule name the scan reports for the line, and the
value that no output may print. CLEAN is a list of lines that are not flagged.
"""

BS = chr(92)
Q = BS + '"'
VALUE = "Zx9" * 8
HEX40 = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0"
GH = "ghp_" + "a1B2c3D4" * 5
JWT = "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0" + ".abcdefghijk"


def _escaped(n):
    """password = <n backslashes>"<value><n backslashes>" """
    return f"password = {BS * n}\"{VALUE}{BS * n}\""


HITS = [
    ("private-key", "-----BEGIN RSA " + "PRIVATE KEY-----", "RSA PRIVATE"),
    ("pgp-private-key", "-----BEGIN PGP " + "PRIVATE KEY BLOCK-----", "PGP PRIVATE"),
    ("putty-private-key", "PuTTY-User-Key-" + "File-3: ssh-ed25519", "ssh-ed25519"),
    ("aws-access-key", "key AKIA" + "ZXCVBNMASDFGHJKL", "ZXCVBNMASDFGHJKL"),
    ("aws-secret-key", f"aws_secret_access_key = {HEX40}", HEX40),
    ("github-token", f"token is {GH}", GH),
    ("gitlab-token", "glpat-" + "a1B2c3D4" * 3, "a1B2c3D4a1B2c3D4"),
    ("anthropic-key", "sk-ant-" + "a1B2c3D4" * 3, "a1B2c3D4a1B2c3D4"),
    ("openai-key", "sk-" + "a1B2c3D4" * 5, "a1B2c3D4a1B2c3D4"),
    ("stripe-key", "sk_live_" + "a1B2c3D4" * 3, "a1B2c3D4a1B2c3D4"),
    ("npm-token", "npm_" + "a1B2c3D4e" * 4, "a1B2c3D4e"),
    ("huggingface-token", "hf_" + "a1B2c3D4" * 5, "a1B2c3D4a1B2c3D4"),
    ("sendgrid-key", "SG." + "a1B2c3D4" * 2 + "a1B2c3" + "." + "a1B2c3D4" * 5 + "a1B", "a1B2c3D4a1B2c3D4"),
    ("digitalocean-token", "dop_v1_" + "a1b2c3d4" * 8, "a1b2c3d4a1b2c3d4"),
    ("google-client-secret", "GOCSPX-" + "a1B2c3D4" * 3, "a1B2c3D4a1B2c3D4"),
    ("google-oauth-token", "ya29." + "a1B2c3D4" * 3, "a1B2c3D4a1B2c3D4"),
    ("slack-token", "xoxb-" + "1234567890-" * 2 + "abcdef", "1234567890-1234567890"),
    ("slack-webhook", "https://hooks.slack.com/services/T0A1B2C3/B0A1B2C3/" + "a1B2c3D4e5F6g7H8", "a1B2c3D4e5F6g7H8"),
    ("google-api-key", "AIza" + "a1B2c3D4" * 4 + "xyz", "a1B2c3D4a1B2c3D4"),
    ("jwt", f"bearer {JWT}", JWT),
    ("bearer-token", "Authorization: Bearer " + "a1B2c3D4" * 4, "a1B2c3D4a1B2c3D4"),
    ("url-credentials", "see https://user:" + "hunter22xyz" + "@example.com/path", "hunter22xyz"),
    ("credential-assignment", f"api_key = {VALUE}", VALUE),
    ("credential-assignment", f'password = "{VALUE}"', VALUE),
    ("credential-assignment", f"export DB_PASSWORD={VALUE}", VALUE),
]
# Escaped quotes: any number of backslashes, JSON inside JSON included.
for _n in (1, 2, 3, 4, 7):
    HITS.append(("credential-assignment", _escaped(_n), VALUE))
HITS += [
    ("credential-assignment", f"{{{Q}token{Q}: {Q}{VALUE}{Q}}}", VALUE),
    ("credential-assignment", f"{{{BS * 3}\"token{BS * 3}\": {BS * 3}\"{VALUE}{BS * 3}\"}}", VALUE),
    ("credential-assignment", f"{{{BS * 5}\"api_key{BS * 5}\":{BS * 5}\"{VALUE}{BS * 5}\"}}", VALUE),
    ("credential-assignment", f"export GH_TOKEN={BS}'{VALUE}{BS}'", VALUE),
]

CLEAN = [
    "password = hunter2",
    "the password is in the vault; token: see the secrets page",
    f"password = {Q}short1{Q}",
    f"password = {BS * 4}\"get_token_from_environment{BS * 4}\"",
    "password = 1234567890123456789",
    "aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "key AKIAIOSFODNN7EXAMPLE",
    "A plain change to the parser.",
]

# Security Policy

## Supported Versions

These project versions are currently being supported with security updates:

| Version | Supported          |
| ------- | ------------------ |
| 4.4.x   | :white_check_mark: |
| < 4.4   | :x:                |


## Sample code

The modules in `wsgidav/samples/` are **sample code**.
They are not maintained, not covered by this security policy and not intended
for production use. Use them at your own risk.
Vulnerability reports against sample code are out of scope.


## Reporting a Vulnerability

<!--
Use this section to tell people how to report a vulnerability.

Tell them where to go, how often they can expect to get an update on a
reported vulnerability, what to expect if the vulnerability is accepted or
declined, etc.
-->

Thank you for reporting a security related issue using a private channel 
instead of opening a public issue!

The security team (i.e. me) will try to acknowledge and respond as quick as 
possible.

### How to report

Please report security issues **only** via a private
[GitHub Security Advisory (GHSA)](https://github.com/mar10/wsgidav/security/advisories/new)
for this repository
(see GitHub's guide on
[privately reporting a security vulnerability](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)).

This keeps the report, discussion, fix, and CVE assignment in one place.

Please do **not** use other channels, such as

- public GitHub issues, pull requests, or discussions,
- email,
- third-party vulnerability platforms or databases (e.g. VulDB, huntr, or
  similar bug bounty / disclosure services),
- requesting a CVE directly from a CVE Numbering Authority (CNA) without going through the GHSA.

Reports submitted through other channels may be ignored or answered late.
A CVE, if applicable, will be requested by the maintainer through the GHSA.

### What to include

To your best knowledge, please

- Include your name and affiliation (if any).
- Include the scope of the vulnerability. Let us know who could use this exploit.
- Mention the affected versions.
- Document steps to identify the vulnerability. It is important that we can 
  reproduce your findings.
- Describe how to exploit vulnerability, give us an attack scenario.
- If known, describe mitigations for the issue.

This project follows a 90 day disclosure timeline.

(See also [Vulnerability Disclosure Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Vulnerability_Disclosure_Cheat_Sheet.html#initial-report).)

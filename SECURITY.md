# Security policy

## Report a problem privately

Please do not open a public issue or PR for a security or privacy problem.

Use GitHub's private reporting instead:

1. Open [github.com/Hepteract-Group/naijaledger/security/advisories/new](https://github.com/Hepteract-Group/naijaledger/security/advisories/new).
2. Describe what you found, how to reproduce it, and what it exposes.
3. Send it. Only the maintainers can see it.

Reports are handled on a best-effort basis, with no guaranteed response time, because the project
is paused. We will tell you when it is fixed, and credit you if you want that.

## What is in scope

- Vulnerabilities in the code in this repository (`/engine`, `/web`, CI workflows, Docker setup).
- Leaked secrets, tokens or keys in the repository history or in a published build.
- Server-side request forgery (SSRF) or path problems in any endpoint that fetches a URL.
- Ways to publish an unreviewed claim, or to change or delete archived source documents.
- **Privacy and data-protection concerns.** A separate privacy contact has not been chosen yet,
  so use the private report above. This includes personal data in the repository, in
  test fixtures, or on a public page that should not be there, and requests from a person to
  correct or remove their own data.

## What is out of scope

- Findings that need physical access to a maintainer's machine.
- Problems in a third-party source's own website. Report those to the source.
- Automated scanner output with no demonstrated impact.
- Disagreements about whether a published fact is right. Open a public issue for corrections to
  public data that contain no personal information.

## Testing rules

Test only against your own local copy. Do not probe a hosted instance without permission. Do not
access, change or keep other people's data. Follow the project's lawful and nonpartisan
principles in the [README](README.md).

# Security Policy

RevOps AI OS is designed to run locally, on your own machine, over your own
revenue data. Because that data is sensitive, please follow these rules.

## Data handling rules

- **Never commit CRM exports** (Salesforce, HubSpot, Pipedrive, etc.) to this
  repository, in issues, or in pull requests.
- **Never commit customer data** of any kind — company names, contact
  information, deal values, or anything else that identifies a real business
  or person.
- **Never commit API keys, tokens, or credentials.** Use `.env` (already
  git-ignored) for local secrets, and `.env.example` as the template.
- **Use synthetic datasets only** when filing public issues, writing tests,
  or sharing reproduction steps. The `examples/datasets/` directory is
  reserved for official synthetic data.

If you accidentally commit real data or a secret, rotate the credential
immediately and contact the maintainers so the history can be cleaned.

## Reporting a vulnerability

Please report security vulnerabilities privately rather than opening a
public issue. Contact the maintainers directly (see repository owner
contact details on GitHub) and include:

- A description of the vulnerability and its potential impact
- Steps to reproduce
- Any relevant logs or code, with all real customer data removed

We will acknowledge reports as soon as possible and work with you on a fix
before any public disclosure.

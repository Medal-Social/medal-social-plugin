# Security Policy

## Reporting a vulnerability

Please **do not open a public issue** for security vulnerabilities. Instead, email security@medalsocial.com with details. We aim to acknowledge reports within 72 hours and to ship a fix or mitigation within 14 days.

## Scope

This repository ships connection settings, listing metadata, assistant skills and documentation for the hosted Medal Social connector. It contains no server code.

In-scope concerns include:

- A credential, token or private customer record committed to this repository
- A server or sign-in address that points anywhere other than Medal Social
- Skill instructions that could lead an assistant to skip an approval, leak workspace data or act in the wrong workspace

Vulnerabilities in the hosted service at `mcp.medalsocial.com` or `app.medalsocial.com` are also welcome at the same address. Problems in an assistant itself, such as Claude or ChatGPT, belong with its vendor.

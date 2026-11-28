# 0007. Keycloak for OIDC identity

- Status: Accepted
- Date: 2026-11-29
- Requirements: AUTH-1, AUTH-4

## Context
We need email/password and Google sign-in now, enterprise SSO later, and the ability to run identity inside a customer's environment for private deployments.

## Decision
Keycloak (Apache 2.0) is the identity provider. The web app uses Authorization Code + PKCE (public client `storey-web`). The API validates RS256 access tokens against Keycloak's JWKS, checking issuer, audience (`storey-api`) and expiry, and maps `sub` to a local user. The API never handles passwords.

## Consequences
- Same identity stack for SaaS and private deployments; SSO/SCIM come through Keycloak.
- Keycloak is memory-hungry (~1–1.5 GB) and must fit the dev Docker budget.
- Theming the login pages is separate work.
